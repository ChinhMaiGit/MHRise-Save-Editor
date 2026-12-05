"""Reader for RE Engine .user files (USR + RSZ): plain-data instances decoded with field layouts.

Layouts (type id -> field list) come from a small table of the public RE_RSZ dump (MIT), see
data/rsz_layouts.json. Only plain fields are decoded; instance links are returned as ("obj", index).
"""

import struct

from functools import lru_cache
from importlib import resources

import json

INTS = {
    "S8": "<b", "U8": "<B", "S16": "<h", "U16": "<H", "S32": "<i", "U32": "<I", "S64": "<q", "U64": "<Q",
    "F32": "<f", "F64": "<d", "Bool": "<?", "Enum": "<i",
}


class RszError(Exception):
    """The file is not a user file this reader understands."""


@lru_cache(maxsize = 1)
def layouts():
    text = resources.files("mhrise_save_bridge").joinpath("data/rsz_layouts.json").read_text(encoding = "utf-8")
    return json.loads(text)


def _align(pos, size):
    return (pos + size - 1) & ~(size - 1)


def _read_value(data, pos, field):
    """Read one element of a field; returns (value, new_pos)."""
    kind = field["type"]
    align = field["align"]
    size = field["size"]
    pos = _align(pos, align)
    if kind in ("String", "Resource"):
        length = struct.unpack_from("<I", data, pos)[0]
        start = pos + 4
        text = bytes(data[start:start + 2 * length]).decode("utf-16le", errors = "replace").rstrip("\x00")
        return text, start + 2 * length
    if kind == "Object" or kind == "UserData":
        return ("obj", struct.unpack_from("<I", data, pos)[0]), pos + 4
    if kind in INTS:
        fmt = INTS[kind]
        width = struct.calcsize(fmt)
        value = struct.unpack_from(fmt, data, pos)[0]
        return value, pos + max(width, size if size < width else width)
    # unknown kinds (vectors, guids, colours, ...): keep the raw bytes
    return bytes(data[pos:pos + size]), pos + size


def read_user(raw, table = None):
    """Return {"root": [instance index...], "instances": [None | (type_name, {field: value})]}."""
    table = table if table is not None else layouts()
    if raw[:3] != b"USR":
        raise RszError("not a USR file")
    rsz_start = struct.unpack_from("<Q", raw, 0x20)[0]
    if raw[rsz_start:rsz_start + 3] != b"RSZ":
        raise RszError("RSZ block not found")
    object_count, instance_count, userdata_count = struct.unpack_from("<iii", raw, rsz_start + 8)
    instance_offset, data_offset, userdata_offset = struct.unpack_from("<3Q", raw, rsz_start + 0x18)
    pos = rsz_start + 0x30
    roots = list(struct.unpack_from(f"<{object_count}i", raw, pos))
    pos = rsz_start + instance_offset
    infos = []
    for index in range(instance_count):
        type_id, crc = struct.unpack_from("<II", raw, pos)
        infos.append((type_id, crc))
        pos += 8
    pos = rsz_start + data_offset
    instances = [None]
    for index in range(1, instance_count):
        type_id, crc = infos[index]
        layout = table.get(f"{type_id:x}")
        if layout is None:
            raise RszError(f"no layout for type {type_id:08x} (instance {index})")
        fields = {}
        for field in layout["fields"]:
            if field["array"]:
                pos = _align(pos, 4)
                count = struct.unpack_from("<I", raw, pos)[0]
                pos += 4
                values = []
                for _ in range(count):
                    value, pos = _read_value(raw, pos, field)
                    values.append(value)
                fields[field["name"]] = values
            else:
                value, pos = _read_value(raw, pos, field)
                fields[field["name"]] = value
        instances.append((layout["name"], fields))
    return {"roots": roots, "instances": instances, "end": pos, "size": len(raw)}
