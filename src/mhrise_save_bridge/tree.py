"""Named view over the class stream: walk every field, decode scalars, address fields by path.

Path syntax: ``Class.field.field[3].field`` - the first part is a top-level class (full name, a
unique ``.suffix`` of it, or an 8-digit hash); later parts are field names (or 8-digit hex hashes
for fields the dictionary does not know); ``[n]`` indexes an array.
"""

import re
import struct

from dataclasses import dataclass

from mhrise_save_bridge import names
from mhrise_save_bridge.stream import (
    TYPE_ARRAY,
    TYPE_CLASS,
    TYPE_STRING,
)

SCALAR_FORMATS = {
    ("S32", 4): "<i",
    ("U32", 4): "<I",
    ("S64", 8): "<q",
    ("U64", 8): "<Q",
    ("F32", 4): "<f",
    ("F64", 8): "<d",
    ("Bool", 1): "<?",
    ("U8", 1): "<B",
    ("S8", 1): "<b",
    ("U16", 2): "<H",
    ("S16", 2): "<h",
}
INTEGER_LIMITS = {
    "<i": (-(1 << 31), (1 << 31) - 1),
    "<I": (0, (1 << 32) - 1),
    "<q": (-(1 << 63), (1 << 63) - 1),
    "<Q": (0, (1 << 64) - 1),
}
PART = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


class TreeError(Exception):
    """A path does not exist or a value does not fit its field."""


@dataclass
class Leaf:
    """One scalar/string/blob slot: owner list + key, so it can be read and replaced in place."""

    container: list  # a Field [hash, type, value] (key 2) or an Array["vals"] list
    key: int
    type_name: str | None
    size: int | None
    string: bool = False

    def raw(self):
        item = self.container[self.key]
        return item[1] if isinstance(item, tuple) else item

    def set_raw(self, data):
        item = self.container[self.key]
        self.container[self.key] = (item[0], data) if isinstance(item, tuple) else data

    def is_string(self):
        return self.string


def decode_scalar(raw, type_name):
    fmt = SCALAR_FORMATS.get((type_name, len(raw)))
    if fmt is None:
        return raw.hex()
    return struct.unpack(fmt, raw)[0]


def encode_scalar(value, type_name, size):
    fmt = SCALAR_FORMATS.get((type_name, size))
    if fmt is None:
        raise TreeError(f"cannot write a {type_name} of {size} bytes")
    if fmt in INTEGER_LIMITS:
        low, high = INTEGER_LIMITS[fmt]
        if not low <= int(value) <= high:
            raise TreeError(f"{value} does not fit {type_name} ({low}..{high})")
        value = int(value)
    elif fmt == "<?":
        value = bool(int(value))
    return struct.pack(fmt, value)


def decode_string(raw):
    return raw.decode("utf-16-le", errors = "replace")


def encode_string(text):
    return text.encode("utf-16-le")


def _is_array(value):
    return isinstance(value, dict) and "vals" in value


def walk_class(cls, class_hash_hint, prefix):
    """Yield (path, leaf_or_None, field_list, class_hash) for every field below a class."""
    class_hash, fields = cls
    for field in fields:
        field_hash, field_type_code, value = field
        name = names.field_name(
            class_hash = class_hash,
            field_hash = field_hash,
        )
        path = f"{prefix}.{name}"
        type_name = names.field_type(
            class_hash = class_hash,
            field_hash = field_hash,
        )
        if field_type_code == TYPE_CLASS:
            yield from walk_class(
                cls = value,
                class_hash_hint = None,
                prefix = path,
            )
        elif field_type_code == TYPE_ARRAY:
            yield from _walk_array(
                array = value,
                field = field,
                type_name = type_name,
                path = path,
            )
        else:
            size = value[0] if isinstance(value, tuple) else None
            yield (
                path,
                Leaf(
                    container = field,
                    key = 2,
                    type_name = type_name,
                    size = size,
                    string = field_type_code == TYPE_STRING,
                ),
                field,
                class_hash,
            )


def _walk_array(array, field, type_name, path):
    for index, item in enumerate(array["vals"]):
        item_path = f"{path}[{index}]"
        if array["at"] == 1:
            yield from walk_class(
                cls = item,
                class_hash_hint = None,
                prefix = item_path,
            )
        elif array["mt"] == TYPE_ARRAY:
            yield from _walk_array(
                array = item,
                field = field,
                type_name = type_name,
                path = item_path,
            )
        else:
            yield (
                item_path,
                Leaf(
                    container = array["vals"],
                    key = index,
                    type_name = type_name,
                    size = array["ms"],
                    string = array["mt"] == TYPE_STRING,
                ),
                None,
                None,
            )


def walk(entries):
    """Yield (path, leaf) for every field in the whole stream (path starts with the class name)."""
    for _, cls in entries:
        prefix = names.class_name(class_hash = cls[0])
        for path, leaf, _, _ in walk_class(
            cls = cls,
            class_hash_hint = None,
            prefix = prefix,
        ):
            yield path, leaf


def leaf_value(leaf):
    if leaf.is_string():
        return decode_string(raw = leaf.raw())
    if leaf.type_name is None:
        return leaf.raw().hex()
    return decode_scalar(
        raw = leaf.raw(),
        type_name = leaf.type_name,
    )


def set_leaf(leaf, value):
    if leaf.is_string():
        leaf.set_raw(data = encode_string(text = str(value)))
        return
    if leaf.type_name is None or leaf.size is None:
        raise TreeError("this field has no known type: read-only")
    leaf.set_raw(
        data = encode_scalar(
            value = value,
            type_name = leaf.type_name,
            size = leaf.size,
        ),
    )


def parse_path(text):
    parts = []
    for match in PART.finditer(text):
        if match.group(1) is not None:
            parts.append(match.group(1))
        else:
            parts.append(int(match.group(2)))
    return parts


def find_leaf(entries, path):
    """Resolve a path to a Leaf. The class part may be a unique suffix / hash."""
    head = path.split("[", 1)[0]
    cuts = [index for index, char in enumerate(head) if char == "."] + [len(head)]
    for cut in reversed(cuts):
        class_hash = names.resolve_class(text = head[:cut])
        if class_hash is None:
            continue
        matches = [cls for _, cls in entries if cls[0] == class_hash]
        if len(matches) == 1:
            return _descend(
                cls = matches[0],
                parts = parse_path(text = path[cut + 1:]),
                path = path,
            )
    raise TreeError(f"unknown or non-unique class in path: {path}")


def _descend(cls, parts, path):
    class_hash, fields = cls
    if not parts or not isinstance(parts[0], str):
        raise TreeError(f"path stops at a class: {path}")
    wanted = parts[0]
    for field in fields:
        label = names.field_name(
            class_hash = class_hash,
            field_hash = field[0],
        )
        if label != wanted:
            continue
        return _descend_value(
            field = field,
            class_hash = class_hash,
            rest = parts[1:],
            path = path,
        )
    raise TreeError(f"no field {wanted} in {names.class_name(class_hash = class_hash)}")


def _descend_value(field, class_hash, rest, path):
    field_hash, type_code, value = field
    type_name = names.field_type(
        class_hash = class_hash,
        field_hash = field_hash,
    )
    if type_code == TYPE_CLASS:
        return _descend(
            cls = value,
            parts = rest,
            path = path,
        )
    if type_code == TYPE_ARRAY:
        if not rest or not isinstance(rest[0], int):
            raise TreeError(f"array needs an [index]: {path}")
        index = rest[0]
        if not 0 <= index < len(value["vals"]):
            raise TreeError(f"index {index} out of range (length {len(value['vals'])}): {path}")
        if value["at"] == 1:
            return _descend(
                cls = value["vals"][index],
                parts = rest[1:],
                path = path,
            )
        if rest[1:]:
            raise TreeError(f"too many path parts: {path}")
        return Leaf(
            container = value["vals"],
            key = index,
            type_name = type_name,
            size = value["ms"],
            string = value["mt"] == TYPE_STRING,
        )
    if rest:
        raise TreeError(f"too many path parts: {path}")
    return Leaf(
        container = field,
        key = 2,
        type_name = type_name,
        size = value[0] if isinstance(value, tuple) else None,
        string = type_code == TYPE_STRING,
    )


def find_array(entries, path):
    """Resolve a path made of plain class fields to the array dict at its end (``vals``, ``at``, ...)."""
    for cut in [index for index, char in enumerate(path) if char == "."][::-1] + [len(path)]:
        class_hash = names.resolve_class(text = path[:cut])
        if class_hash is None:
            continue
        matches = [cls for _, cls in entries if cls[0] == class_hash]
        if len(matches) != 1:
            continue
        cls = matches[0]
        for part in path[cut + 1:].split("."):
            found = [
                field for field in cls[1]
                if names.field_name(
                    class_hash = cls[0],
                    field_hash = field[0],
                ) == part
            ]
            if len(found) != 1:
                raise TreeError(f"no field {part} in {path}")
            value = found[0][2]
            if _is_array(value = value):
                return value
            cls = value
        raise TreeError(f"path does not end at an array: {path}")
    raise TreeError(f"unknown or non-unique class in path: {path}")


def leaf_in(cls, path):
    """Leaf at ``a.b[1].c`` inside one class value (an array element)."""
    return _descend(
        cls = cls,
        parts = parse_path(text = path),
        path = path,
    )
