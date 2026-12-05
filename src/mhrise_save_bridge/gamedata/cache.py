"""The local names/icons cache built from the user's own game (see build.py). Missing cache = empty lookups."""

import json

from pathlib import Path

from mhrise_save_bridge.gamedata import augment as augment_module
from mhrise_save_bridge.gamedata import build
from mhrise_save_bridge.gamedata import melding as melding_module
from mhrise_save_bridge.gamedata import research as research_module
from mhrise_save_bridge.gamedata import rules

AREAS = (
    "items",
    "decorations",
    "weapons",
    "armors",
    "talismans",
    "skills",
)


class GameNames:
    """Name lookups from names.json; every lookup returns None when there is no cache or no entry."""

    def __init__(self, data = None, icon_dir = None, melding_data = None, research_data = None, augment_data = None):
        self.data = data or {}
        self.icon_dir = Path(icon_dir) if icon_dir else None
        self.melding = melding_module.Melding(data = melding_data) if melding_data else None
        self.research = research_module.Research(data = research_data) if research_data else None
        self.augment = augment_module.Augment(data = augment_data) if augment_data else None

    @property
    def available(self):
        return bool(self.data)

    def _get(self, area, number):
        return self.data.get(area, {}).get(str(number))

    def item(self, item_id):
        return self._get("items", item_id)

    def decoration(self, deco_id):
        return self._get("decorations", deco_id)

    def weapon(self, weapon_id):
        return self._get("weapons", weapon_id)

    def armor(self, armor_id):
        return self._get("armors", armor_id)

    def armor_series(self, armor_id):
        return self._get("armor_series", armor_id)

    def talisman(self, talisman_id):
        return self._get("talismans", talisman_id)

    def skill(self, skill_id):
        return self._get("skills", skill_id)

    def item_icon(self, item_id):
        """(path to the glyph PNG or None, icon colour index or None)."""
        entry = self.data.get("item_icons", {}).get(str(item_id))
        if entry is None or self.icon_dir is None:
            return None, None
        path = self.icon_dir / f"{entry[0]}.png"
        return (path if path.exists() else None), entry[1]

    def _tint(self, table, index):
        colors = self.data.get("tints", {}).get(table, [])
        if isinstance(index, int) and 0 <= index < len(colors):
            return tuple(colors[index])
        return None

    def item_tint(self, color):
        """The game's RGB for an item colour index, or None (cache without the colour table, or index 50/51)."""
        return self._tint("item", color)

    def gear_icon(self, gear_id):
        """(PNG path or None, RGB tint or None) of a weapon, armor piece or talisman: grey glyph + rarity colour."""
        entry = self.data.get("gear_icons", {}).get(str(gear_id))
        if entry is None or self.icon_dir is None:
            return None, None
        path = self.icon_dir / f"equip_{entry[0]}.png"
        return (path if path.exists() else None), self._tint("rare", entry[1])

    def deco_icon(self, deco_id):
        """(PNG path or None, RGB tint or None) of a decoration or Rampage decoration."""
        entry = self.data.get("deco_icons", {}).get(str(deco_id))
        if entry is None or self.icon_dir is None:
            return None, None
        path = self.icon_dir / f"{entry[0]}.png"
        return (path if path.exists() else None), self._tint("item", entry[1])

    def coverage(self):
        """{area: [named, total]} of the game tables, as measured when the cache was built."""
        return self.data.get("coverage", {})

    def weapon_class(self, weapon_id):
        entry = rules.WEAPON_CLASSES.get(weapon_id >> 20)
        return entry[0] if entry else None


def load(cache_dir = None):
    folder = Path(cache_dir) if cache_dir else build.default_cache_dir()
    path = folder / "names.json"
    if not path.exists():
        return GameNames()
    try:
        data = json.loads(path.read_text(encoding = "utf-8"))
    except (OSError, ValueError):
        return GameNames()
    if data.get("format") != build.CACHE_FORMAT:
        return GameNames()
    melding_data = None
    try:
        loaded = json.loads((folder / "melding.json").read_text(encoding = "utf-8"))
        if loaded.get("format") == melding_module.FORMAT:
            melding_data = loaded
    except (OSError, ValueError):
        pass
    research_data = None
    try:
        loaded = json.loads((folder / "research.json").read_text(encoding = "utf-8"))
        if loaded.get("format") == research_module.FORMAT:
            research_data = loaded
    except (OSError, ValueError):
        pass
    augment_data = None
    try:
        loaded = json.loads((folder / "augment.json").read_text(encoding = "utf-8"))
        if loaded.get("format") == augment_module.FORMAT:
            augment_data = loaded
    except (OSError, ValueError):
        pass
    return GameNames(
        data = data,
        icon_dir = folder / "icons",
        melding_data = melding_data,
        research_data = research_data,
        augment_data = augment_data,
    )


_current = None


def current():
    """The process-wide names (loaded once; reload() after build-cache)."""
    global _current
    if _current is None:
        _current = load()
    return _current


def reload():
    global _current
    _current = None
    return current()


def use(names):
    """Install a GameNames (or None to reload from disk): for tests."""
    global _current
    _current = names
