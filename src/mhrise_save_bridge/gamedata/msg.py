"""Reader for RE Engine .msg files (GMSG, version 0x20220626): entry name -> text per language.

The string pool after the data offset is lightly obfuscated (rolling XOR with a 16-byte key);
the layout and key were worked out from the files themselves, no third-party code is used.
"""

import struct

MAGIC = b"GMSG"
KEY = bytes([0xCF, 0xCE, 0xFB, 0xF8, 0xEC, 0x0A, 0x33, 0x66, 0x93, 0xA9, 0x1D, 0x93, 0x50, 0x39, 0x5F, 0x09])
LANG_ENGLISH = 1


class MsgError(Exception):
    """The file is not a message file this reader understands."""


def _decrypt(data, base):
    out = bytearray(data)
    prev = 0
    for index in range(base, len(data)):
        cipher = data[index]
        out[index] = prev ^ cipher ^ KEY[(index - base) & 15]
        prev = cipher
    return out


def _text(data, offset):
    end = offset
    while end + 1 < len(data) and data[end:end + 2] != b"\x00\x00":
        end += 2
    return bytes(data[offset:end]).decode("utf-16le", errors = "replace")


def read_msg(raw, lang = LANG_ENGLISH):
    """Return {entry_name: text} for one language index (1 = English)."""
    if len(raw) < 0x50 or raw[4:8] != MAGIC:
        raise MsgError("not a GMSG file")
    version = struct.unpack_from("<I", raw, 0)[0]
    if version != 0x20220626:
        raise MsgError(f"unsupported message version {version:#x}")
    entry_count, attribute_count, lang_count = struct.unpack_from("<III", raw, 0x10)
    data_offset = struct.unpack_from("<Q", raw, 0x20)[0]
    if lang >= lang_count:
        raise MsgError("language index out of range")
    data = _decrypt(raw, data_offset)
    table = 0x48
    result = {}
    for index in range(entry_count):
        entry = struct.unpack_from("<Q", raw, table + 8 * index)[0]
        name_offset = struct.unpack_from("<Q", raw, entry + 24)[0]
        text_offset = struct.unpack_from("<Q", raw, entry + 40 + 8 * lang)[0]
        result[_text(data, name_offset)] = _text(data, text_offset)
    return result
