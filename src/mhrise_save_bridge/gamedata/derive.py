"""Id -> message key tables for decorations and skills, derived from the game's own tables.

The key files number their entries in two series (base game and expansion), and the id tables do not line up
with the key numbers by one fixed offset. Nothing about those numbers is typed in here: both are read from the
game's tables when the cache is built.

* skills: the id table has no holes and the key file has one key per skill, so the n-th id (sorted) takes the
  n-th key (sorted).
* decorations: the id table has holes (ids without a decoration), so the rank trick fails. Instead every row
  carries its decoration level and the key's text ends in that level ("Attack Jewel 2"): for each id offset we
  count the rows whose text level fits, then pick the two-piece offset (one for the low ids, one for the high ids,
  and the id where it switches) that fits the most rows. The result is checked again by `family_conflicts`.
"""

import re

from collections import Counter

RAMPAGE_BASE = 0x100001  # Rampage decorations are named by another file
LEVEL_AT_END = re.compile(r"(\d+)\s*$")
KEY_NUMBER = re.compile(r"^(?P<prefix>.*?)(?P<digits>\d+)_Name$")


def key_numbers(texts, prefix):
    """{number: key} of the keys `<prefix><digits>_Name`."""
    found = {}
    for key in texts:
        match = KEY_NUMBER.match(key)
        if match and match.group("prefix") == prefix:
            found[int(match.group("digits"))] = key
    return found


def skill_keys(rows, texts):
    """{skill id: key} by rank; empty when ids and keys are not one-to-one."""
    keys = key_numbers(texts = texts, prefix = "PlayerSkill_")
    ids = sorted({row["_Id"] for row in rows})
    if not ids or len(ids) != len(keys):
        return {}
    return dict(zip(ids, (keys[number] for number in sorted(keys))))


def _text_level(text):
    match = LEVEL_AT_END.search(text or "")
    return int(match.group(1)) if match else None


def deco_keys(rows, texts):
    """{decoration id: key} for the game's decorations (not the Rampage ones)."""
    keys = key_numbers(texts = texts, prefix = "Decorations_")
    levels = {row["_Id"]: row.get("_DecorationLv") for row in rows if row["_Id"] < RAMPAGE_BASE}
    ids = sorted(levels)
    if not ids or not keys:
        return {}
    offsets = sorted({number - deco_id for number in keys for deco_id in ids[:3] + ids[-3:]} | set(range(-3, 4)))
    good = {}
    for offset in offsets:
        marks = []
        for deco_id in ids:
            number = deco_id + offset
            text = texts.get(keys[number]) if number in keys else None
            marks.append(1 if text is not None and _text_level(text) == levels[deco_id] else 0)
        if sum(marks) >= max(2, len(ids) // 10):
            good[offset] = marks
    best = None
    for low, low_marks in good.items():
        prefix = [0]
        for mark in low_marks:
            prefix.append(prefix[-1] + mark)
        for high, high_marks in good.items():
            high_prefix = [0]
            for mark in high_marks:
                high_prefix.append(high_prefix[-1] + mark)
            for split in range(len(ids) + 1):
                score = prefix[split] + high_prefix[-1] - high_prefix[split]
                if best is None or score > best[0]:
                    best = (score, low, high, split)
    if best is None:
        return {}
    _, low, high, split = best
    mapping = {}
    for position, deco_id in enumerate(ids):
        number = deco_id + (low if position < split else high)
        if number in keys:
            mapping[deco_id] = keys[number]
    return mapping


def family_conflicts(rows, mapping, texts):
    """Names with one text stem (e.g. "Attack Jewel") must all carry the same first skill: returns the number of rows that disagree."""
    families = {}
    for row in rows:
        key = mapping.get(row["_Id"])
        text = texts.get(key) if key else None
        if text:
            stem = LEVEL_AT_END.sub("", text).strip().rstrip("+").strip()
            families.setdefault(stem, []).append(row["_SkillIdList"][0])
    return sum(len(skills) - Counter(skills).most_common(1)[0][1] for skills in families.values())
