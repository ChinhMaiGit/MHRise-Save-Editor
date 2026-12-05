"""Colour tables of the game's icon GUI files (itemicon.gui / equipicon.gui), read from the user's own game.

Both files hold one panel block per colour clip; every block ends in a "ColorScale" property whose x/y/z
doubles are the RGB multiplier the game applies to the grey glyph. Blocks sit at a fixed stride in clip order:
itemicon.gui = [ITEM_ICON_COLOR_00 .. _17] (checked on item groups: colour 8 = Potion/Herb green, 9 = poison purple,
7 = red); equipicon.gui = [default, rare_col1..10, comn_col1..17] (its last four blocks equal item colours 14-17).
"""

import struct

MARKER = b"ColorScale\x00"
RGB_OFFSETS = (80, 48, 16)  # bytes before the marker: the x, y and z doubles of the colour


class TintError(Exception):
    """The GUI file does not look like the layout this reader knows."""


def read_blocks(raw, count):
    """The first `count` equally spaced ColorScale blocks as [(r, g, b)] of 0..255 ints; TintError when the file differs."""
    positions = []
    start = 0
    while True:
        found = raw.find(MARKER, start)
        if found < 0:
            break
        positions.append(found)
        start = found + 1
    if len(positions) < count:
        raise TintError(f"{len(positions)} ColorScale blocks found, {count} expected")
    stride = positions[1] - positions[0]
    run = positions[:count]
    if any(b - a != stride for a, b in zip(run, run[1:])):
        raise TintError("ColorScale blocks are not evenly spaced")
    result = []
    for position in run:
        rgb = []
        for offset in RGB_OFFSETS:
            value = struct.unpack_from("<d", raw, position - offset)[0]
            if not 0.0 <= value <= 1.0:
                raise TintError("a colour value is outside 0..1")
            rgb.append(round(value * 255))
        result.append(tuple(rgb))
    return result


def item_tints(raw):
    """Item/decoration colour index n (ItemData._IconColor, 0..17) -> RGB: block n of itemicon.gui."""
    return read_blocks(raw, 18)


def rarity_and_common_tints(raw):
    """(rarity tints for _Rare 0..9, common tints comn_col1..17) from equipicon.gui."""
    blocks = read_blocks(raw, 28)
    return blocks[1:11], blocks[11:28]
