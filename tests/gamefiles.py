"""Synthetic stand-ins for game files (made-up names and numbers, nothing from the real game)."""

import json
import struct

from importlib import resources

from mhrise_save_bridge.gamedata import msg
from mhrise_save_bridge.gamedata import rsz


def make_msg(entries, lang_count = 3):
    """GMSG v0x20220626 with {name: [text per language]}; the string pool is encrypted like the game's."""
    count = len(entries)
    header = 0x48
    table_end = header + 8 * count
    lang_offset = table_end
    entry_start = (lang_offset + 4 * lang_count + 7) & ~7
    entry_size = 40 + 8 * lang_count
    pool_start = entry_start + entry_size * count
    pool = bytearray()
    spots = []
    for name, texts in entries.items():
        offsets = []
        for text in [name] + list(texts):
            offsets.append(pool_start + len(pool))
            pool += text.encode("utf-16le") + b"\x00\x00"
        spots.append(offsets)
    raw = bytearray(pool_start)
    struct.pack_into("<I4sQ", raw, 0, 0x20220626, b"GMSG", 0x10)
    struct.pack_into("<III", raw, 0x10, count, 0, lang_count)
    struct.pack_into("<5Q", raw, 0x20, pool_start, 0, lang_offset, 0, 0)
    for index, offsets in enumerate(spots):
        entry = entry_start + entry_size * index
        struct.pack_into("<Q", raw, header + 8 * index, entry)
        struct.pack_into("<Q", raw, entry + 24, offsets[0])
        for lang in range(lang_count):
            struct.pack_into("<Q", raw, entry + 40 + 8 * lang, offsets[1 + lang])
    for lang in range(lang_count):
        struct.pack_into("<I", raw, lang_offset + 4 * lang, lang)
    out = bytearray(raw)
    previous = 0
    for position, plain in enumerate(pool):
        cipher = plain ^ previous ^ msg.KEY[position & 15]
        out.append(cipher)
        previous = cipher
    return bytes(out)


def layouts():
    return rsz.layouts()


def type_id(class_name):
    for key, layout in layouts().items():
        if layout["name"] == class_name:
            return int(key, 16)
    raise KeyError(class_name)


def _pack_field(field, value, position):
    kind = field["type"]
    out = bytearray()
    out += bytes((-position - 0) % field["align"] if field["align"] > 1 else 0) if False else b""
    return out


def make_user(root_class, param_class, rows):
    """A .user file: one root object whose `_Param` array points at one instance per row (dict of field -> value)."""
    table = layouts()
    param_layout = table[f"{type_id(param_class):x}"]
    root_layout = table[f"{type_id(root_class):x}"]
    count = len(rows)
    data = bytearray()
    base = 0x30 + 0x30 + 4  # RSZ header end (+ object table) is irrelevant: data is aligned to 16 below

    def align(size):
        while len(data) % size:
            data.append(0)

    for row in rows:
        for field in param_layout["fields"]:
            if field["array"]:
                align(4)
                values = row.get(field["name"], [])
                data += struct.pack("<I", len(values))
                for value in values:
                    align(field["align"])
                    data += struct.pack(rsz.INTS[field["type"]], value)
                continue
            align(field["align"])
            value = row.get(field["name"], 0)
            data += struct.pack(rsz.INTS[field["type"]], value)
    align(4)
    data += struct.pack("<I", count)
    for index in range(count):
        data += struct.pack("<I", index + 1)
    object_count = 1
    instance_count = count + 2
    info = struct.pack("<II", 0, 0)
    info += struct.pack("<II", type_id(param_class), int(param_layout.get("crc", "0") or 0, 16) if False else 0) * count
    info += struct.pack("<II", type_id(root_class), 0)
    instance_offset = 0x30 + 4 * object_count
    data_offset = (instance_offset + len(info) + 15) & ~15
    rsz_block = bytearray(0x30 + 4 * object_count)
    struct.pack_into("<4sIiiiiQQQ", rsz_block, 0, b"RSZ\x00", 0x10, object_count, instance_count, 0, 0,
                     instance_offset, data_offset, data_offset)
    struct.pack_into("<i", rsz_block, 0x30, count + 1)
    rsz_block += info
    while len(rsz_block) < data_offset:
        rsz_block.append(0)
    rsz_block += data
    header = bytearray(0x30)
    header[:4] = b"USR\x00"
    struct.pack_into("<QQQ", header, 0x10, 0x30, 0x30, 0x30)
    return bytes(header) + bytes(rsz_block)


def make_tex_rgba(width, height, painter):
    """A version-28 .tex with uncompressed RGBA (DXGI 28); painter(x, y) -> (r, g, b, a)."""
    pixels = bytearray()
    for y in range(height):
        for x in range(width):
            pixels += bytes(painter(x, y))
    raw = bytearray(0x38)
    raw[:4] = b"TEX\x00"
    struct.pack_into("<IHHHBB", raw, 4, 28, width, height, 1, 1, 0x10)
    struct.pack_into("<I", raw, 0x10, 28)
    struct.pack_into("<QII", raw, 0x28, 0x38, width * 4, len(pixels))
    return bytes(raw) + bytes(pixels)
