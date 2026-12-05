"""Hash -> name dictionary (class and field names) and murmur3 helpers."""

import json

from functools import lru_cache
from importlib import resources

from mhrise_save_bridge.constants import HASH_SEED
from mhrise_save_bridge.murmur import murmur3_32


@lru_cache(maxsize = 1)
def table():
    """{class_hash(int): {"name": str, "fields": {field_hash(int): {"name", "type", "array"}}}}"""
    text = resources.files("mhrise_save_bridge").joinpath("data/names.json").read_text(encoding = "utf-8")
    raw = json.loads(text)
    return {
        int(class_hash, 16): {
            "name": entry["name"],
            "fields": {int(field_hash, 16): field for field_hash, field in entry["fields"].items()},
        }
        for class_hash, entry in raw.items()
    }


def hash_name(name):
    return murmur3_32(
        data = name.encode("ascii"),
        seed = HASH_SEED,
    )


def class_name(class_hash):
    entry = table().get(class_hash)
    return entry["name"] if entry else f"{class_hash:08x}"


def field_name(class_hash, field_hash):
    entry = table().get(class_hash)
    if entry is not None and field_hash in entry["fields"]:
        return entry["fields"][field_hash]["name"]
    return f"{field_hash:08x}"


def field_type(class_hash, field_hash):
    entry = table().get(class_hash)
    if entry is not None and field_hash in entry["fields"]:
        return entry["fields"][field_hash]["type"]
    return None


def resolve_class(text):
    """Class hash from a full/suffix class name or an 8-digit hex hash; None when unknown."""
    text = text.strip()
    if len(text) == 8:
        try:
            return int(text, 16)
        except ValueError:
            pass
    matches = [
        class_hash
        for class_hash, entry in table().items()
        if entry["name"] == text or entry["name"].endswith("." + text)
    ]
    return matches[0] if len(matches) == 1 else None
