"""Augmentation (Qurious Crafting) and Rampage rules, read from the game's own tables at build-cache time (never shipped).

Files (natives/stm/data/define/player/equip/custombuildup/*.user.2, patch pak over base pak, see docs/augment-tables.md):
- custombuildupbaseuserdata: one row per (table, id): category, level, capacity cost, value list + lot (chance) list
- custombuilduparmorlotuserdata: per (table, id) the chance weight of the armor lottery
- custombuildupweptableuserdata: per (weapon table, category) the ids that category offers
- custombuildupequipskilldetailuserdata: capacity cost of every armor-skill augmentation (= the row level)
- armor / weapon base data: _CustomTableNo (which table applies) and _CustomCost (capacity)
- hyakuryudecobasedata / weapon base data: Rampage decorations and Rampage skill choices
"""

FORMAT = 1

# category meaning: weapons 1-9 are named by the game (custombuildupcategory_name_mr); armor 13/14/15/19/20 only by the data
ARMOR_CATEGORIES = {
    13: "Defense",
    14: "Resistance",
    15: "Slot swap (unverified)",
    19: "Slots (unverified)",
    20: "Skill",
}
ELEMENTS = ("Fire", "Water", "Ice", "Thunder", "Dragon")
# categories whose rows are seen on real gear and whose meaning is decoded well enough to write
ARMOR_EDITABLE = (13, 14, 20)
WEAPON_EDITABLE = (1, 2, 3, 4, 5)
MAX_ROWS = 7
RAMPAGE_FREE = 0x100000  # _HyakuryuDecoId of "no Rampage decoration"


def extract(tables):
    """tables: dicts of row lists  ->  the compact rules dict (JSON-able).

    Keys: base, armor_lot, weptable, skill_cost, armor, weapon, ramp_deco, category_names.
    """
    rows = {}
    for row in tables["base"]:
        lots = list(row["_LotTable"])
        while lots and lots[-1] == 0:
            lots.pop()
        values = list(row["_ValueTable"])[:len(lots)]
        rows.setdefault(str(row["_TableNo"]), {})[str(row["_Id"])] = [
            row["_CategoryId"],
            row["_Lv"],
            row["_Cost"],
            values,
            lots,
        ]
    armor_lot = {}
    for row in tables["armor_lot"]:
        armor_lot.setdefault(str(row["_TableNo"]), {})[str(row["_Id"])] = row["_LotNum"]
    weptable = {}
    for row in tables["weptable"]:
        weptable.setdefault(str(row["_TableNo"]), {})[str(row["_CategoryId"])] = [i for i in row["_IdTable"] if i]
    return {
        "format": FORMAT,
        "base": rows,
        "armor_lot": armor_lot,
        "weptable": weptable,
        "skill_cost": {str(row["_SkillId"]): row["_Cost"] for row in tables["skill_detail"]},
        "armor": {
            str(row["_Id"]): [row["_CustomTableNo"], row["_CustomCost"], [s for s in row["_SkillList"] if s]]
            for row in tables["armor"] if row["_CustomTableNo"]
        },
        "weapon": {
            str(row["_Id"]): [
                row["_CustomTableNo"],
                row["_CustomCost"],
                list(row["_HyakuryuSlotNumList"]),
                [s for s in row["_HyakuryuSkillIdList"] if s],
            ]
            for row in tables["weapon"] if row["_CustomTableNo"] or any(row["_HyakuryuSlotNumList"]) or any(row["_HyakuryuSkillIdList"])
        },
        "ramp_deco": {
            str(row["_Id"]): [row["_SlotType"], all(row["_WeaponEquipFlag"])]
            for row in tables["ramp_deco"]
        },
        "category_names": tables.get("category_names", {}),
    }


class Verdict:
    """errors refuse the edit (without --allow-invalid); warnings are only printed."""

    def __init__(self):
        self.errors = []
        self.warnings = []

    @property
    def ok(self):
        return not self.errors


class Augment:
    """Legality questions answered from the rules dict."""

    def __init__(self, data):
        self.data = data

    # ---- lookups ----

    def armor_info(self, armor_id):
        """(table, capacity, own skill ids) or None when the piece cannot be augmented."""
        entry = self.data["armor"].get(str(armor_id))
        return tuple(entry) if entry else None

    def weapon_info(self, weapon_id):
        """(table, capacity, rampage slot counts, rampage skill choices) or None when unknown."""
        entry = self.data["weapon"].get(str(weapon_id))
        return tuple(entry) if entry else None

    def row(self, table, row_id):
        entry = self.data["base"].get(str(table), {}).get(str(row_id))
        if entry is None:
            return None
        category, level, cost, values, lots = entry
        return {"category": category, "level": level, "cost": cost, "values": values, "lots": lots}

    def lot(self, table, row_id):
        return self.data["armor_lot"].get(str(table), {}).get(str(row_id), 0)

    def skill_cost(self, skill_id):
        return self.data["skill_cost"].get(str(skill_id))

    def skills(self):
        """Skill ids an armor skill augmentation may name -> their capacity cost (= row level)."""
        return {int(key): cost for key, cost in self.data["skill_cost"].items()}

    def category_name(self, category, armor):
        if armor:
            return ARMOR_CATEGORIES.get(category, f"category {category}")
        return self.data.get("category_names", {}).get(str(category), f"category {category}")

    # ---- armor ----

    def armor_options(self, armor_id):
        """[{id, category, level, cost, values, lots, weight, note}] the armor's table offers (rows with a use)."""
        info = self.armor_info(armor_id)
        if info is None:
            return []
        table = info[0]
        result = []
        for key, entry in sorted(self.data["base"].get(str(table), {}).items(), key = lambda item: (item[1][0], int(item[0]))):
            row_id = int(key)
            category, level, cost, values, lots = entry
            if category not in ARMOR_CATEGORIES:
                continue
            weight = self.lot(table, row_id)
            if weight == 0 and cost <= 0:
                continue
            if category == 20 and cost < 0 and not info[2]:
                continue  # nothing to lower
            result.append({
                "id": row_id,
                "category": category,
                "level": level,
                "cost": cost,
                "values": values,
                "lots": lots,
                "weight": weight,
                "editable": category in ARMOR_EDITABLE,
            })
        return result

    def freeing_rows(self, armor_id):
        """{row id: cost} of the rows the piece's dropdown offers that GIVE capacity (negative cost).

        Same filter as armor_options, and a skill-lowering row only counts when the piece has own skills to lower.
        """
        info = self.armor_info(armor_id)
        if info is None:
            return {}
        return {
            option["id"]: option["cost"]
            for option in self.armor_options(armor_id)
            if option["cost"] < 0 and option["editable"] and (option["category"] != 20 or info[2])
        }

    def _free_hint(self, armor_id):
        rows = self.freeing_rows(armor_id)
        if not rows:
            return ""
        return "; capacity is freed by rows with a NEGATIVE cost: " + ", ".join(f"{row_id} (cost {cost})" for row_id, cost in sorted(rows.items()))

    def check_armor(self, armor_id, rows):
        """rows: [(id, value_index, skill_id)]. Returns a Verdict."""
        verdict = Verdict()
        info = self.armor_info(armor_id)
        if info is None:
            verdict.errors.append("this armor piece has no augmentation table (_CustomTableNo 0): not augmentable")
            return verdict
        table, capacity, own_skills = info
        if len(rows) > MAX_ROWS:
            verdict.errors.append(f"{len(rows)} entries, the save holds {MAX_ROWS}")
        total = 0
        for row_id, value_index, skill_id in rows:
            row = self.row(table, row_id)
            if row is None:
                verdict.errors.append(f"row {row_id} is not in augmentation table {table} of this piece")
                continue
            total += row["cost"]
            category = row["category"]
            if category not in ARMOR_CATEGORIES:
                verdict.errors.append(f"row {row_id}: category {category} is not an armor category")
                continue
            if category not in ARMOR_EDITABLE:
                verdict.errors.append(f"row {row_id}: category {category} ({ARMOR_CATEGORIES[category]}) is not decoded well enough to write, never seen on real gear")
            weight = self.lot(table, row_id)
            if weight == 0:
                if row["cost"] <= 0:
                    verdict.errors.append(f"row {row_id}: weight 0 in the armor lottery and no capacity cost (not a normal result)")
                else:
                    verdict.warnings.append(f"row {row_id}: weight 0 in the armor lottery (the game never rolls it directly; a real piece carries one)")
            lots = row["lots"]
            if not 0 <= value_index < len(lots) or lots[value_index] == 0:
                verdict.errors.append(f"row {row_id}: value index {value_index} is not rollable (rollable: {[i for i, c in enumerate(lots) if c]})")
            if category == 20 and row["cost"] < 0:
                # the skill-lowering row: takes one level off a skill the piece already has and gives capacity; it has no tier
                if skill_id not in own_skills:
                    verdict.errors.append(f"row {row_id}: a skill-lowering row must name one of this piece's own skills {sorted(own_skills)}, not {skill_id}")
                else:
                    verdict.warnings.append(f"row {row_id}: skill-lowering row (frees {-row['cost']}): not seen on any real piece, the game's exact rule for it is unverified")
            elif category == 20:
                cost = self.skill_cost(skill_id)
                if cost is None:
                    verdict.errors.append(f"row {row_id}: skill {skill_id} is not in the armor skill augmentation list")
                elif cost != row["level"]:
                    verdict.errors.append(f"row {row_id}: skill {skill_id} needs the level-{cost} row, not level {row['level']}")
            elif skill_id:
                verdict.errors.append(f"row {row_id}: a skill id belongs only to skill rows (category 20)")
        if total > capacity:
            verdict.errors.append(f"capacity: entries cost {total}, this piece holds {capacity}{self._free_hint(armor_id)}")
        elif rows and total < capacity:
            verdict.warnings.append(f"capacity: entries cost {total} of {capacity}; every real piece in the research was filled to exactly the capacity")
        return verdict

    # ---- weapons ----

    def weapon_options(self, weapon_id):
        info = self.weapon_info(weapon_id)
        if info is None or not info[0]:
            return []
        table = info[0]
        result = []
        for category_text, ids in sorted(self.data["weptable"].get(str(table), {}).items(), key = lambda item: int(item[0])):
            category = int(category_text)
            for row_id in ids:
                row = self.row(table, row_id)
                if row is None:
                    continue
                result.append({
                    "id": row_id,
                    "category": category,
                    "level": row["level"],
                    "cost": row["cost"],
                    "values": row["values"],
                    "lots": row["lots"],
                    "editable": category in WEAPON_EDITABLE,
                })
        return result

    def weapon_capacity(self, weapon_id, open_ids):
        """Capacity = the weapon's base value + the value of every unlocked Anomaly slot (category 7 rows)."""
        info = self.weapon_info(weapon_id)
        total = info[1]
        for row_id in open_ids:
            row = self.row(info[0], row_id)
            if row and row["category"] == 7 and row["values"]:
                total += row["values"][0]
        return total

    def weapon_prerequisites(self, weapon_id, row_ids):
        """Ids a weapon must have unlocked to use row_ids: the rows themselves + every lower level of their category."""
        info = self.weapon_info(weapon_id)
        needed = []
        for row_id in row_ids:
            for ids in self.data["weptable"].get(str(info[0]), {}).values():
                if row_id in ids:
                    needed += ids[:ids.index(row_id) + 1]
        return sorted(set(needed))

    def check_weapon(self, weapon_id, rows, open_ids = None):
        """rows: [(id, value_index, skill_id)]; open_ids: the weapon's unlocked ids (_CustomOpenIdArray).

        With open_ids the capacity (base + unlocked Anomaly slots) is enforced and every row must be unlocked; without, only
        the table rules are checked.
        """
        verdict = Verdict()
        info = self.weapon_info(weapon_id)
        if info is None or not info[0]:
            verdict.errors.append("this weapon has no augmentation table (_CustomTableNo 0): not augmentable")
            return verdict
        table = info[0]
        if len(rows) > MAX_ROWS:
            verdict.errors.append(f"{len(rows)} entries, the save holds {MAX_ROWS}")
        offered = {row_id: int(category) for category, ids in self.data["weptable"].get(str(table), {}).items() for row_id in ids}
        categories = {}
        total = 0
        for row_id, value_index, skill_id in rows:
            row = self.row(table, row_id)
            if row is None or row_id not in offered:
                verdict.errors.append(f"row {row_id} is not offered to this weapon (augmentation table {table})")
                continue
            total += row["cost"]
            category = row["category"]
            if category not in WEAPON_EDITABLE:
                verdict.errors.append(f"row {row_id}: category {category} ({self.category_name(category, False)}) is not decoded well enough to write")
            if open_ids is not None and row_id not in open_ids:
                verdict.errors.append(f"row {row_id} is not unlocked on this weapon")
            categories[category] = categories.get(category, 0) + 1
            lots = row["lots"]
            if not 0 <= value_index < len(lots) or lots[value_index] == 0:
                verdict.errors.append(f"row {row_id}: value index {value_index} is not rollable (rollable: {[i for i, c in enumerate(lots) if c]})")
            if skill_id:
                verdict.errors.append(f"row {row_id}: weapon rows carry no skill id")
        for category, count in categories.items():
            if count > 1:
                verdict.warnings.append(f"{count} rows of category {category} ({self.category_name(category, False)}): the one real weapon has one row per category")
        if open_ids is not None:
            capacity = self.weapon_capacity(weapon_id, open_ids)
            if total > capacity:
                verdict.errors.append(f"capacity: entries cost {total}, this weapon holds {capacity} (base {info[1]} + unlocked Anomaly slots)")
            elif rows and total < capacity:
                verdict.warnings.append(f"capacity: entries cost {total} of {capacity}; the one real weapon was filled to exactly the capacity")
        elif rows:
            verdict.warnings.append(f"capacity not checked (unlocked ids unknown): entries cost {total}")
        return verdict

    # ---- Rampage ----

    def rampage_skill_choices(self, weapon_id):
        info = self.weapon_info(weapon_id)
        return list(info[3]) if info else []

    def rampage_slot_level(self, weapon_id):
        """Highest Rampage slot level the weapon has (0 = none)."""
        info = self.weapon_info(weapon_id)
        if not info:
            return 0
        return max([index + 1 for index, count in enumerate(info[2]) if count] or [0])

    def rampage_decos(self, weapon_id):
        """{deco id: slot level} of the Rampage decorations that fit the weapon's Rampage slot (universal ones only)."""
        level = self.rampage_slot_level(weapon_id)
        return {
            int(key): slot
            for key, (slot, universal) in self.data["ramp_deco"].items()
            if universal and slot <= level
        }

    def check_rampage(self, weapon_id, skill_id = None, deco_id = None):
        verdict = Verdict()
        if skill_id:
            choices = self.rampage_skill_choices(weapon_id)
            if skill_id not in choices:
                verdict.errors.append(f"Rampage skill {skill_id} is not one of this weapon's choices {choices}")
        if deco_id is not None and deco_id != RAMPAGE_FREE:
            level = self.rampage_slot_level(weapon_id)
            entry = self.data["ramp_deco"].get(str(deco_id))
            if entry is None:
                verdict.errors.append(f"Rampage decoration {deco_id} does not exist")
            elif level == 0:
                verdict.errors.append("this weapon has no Rampage slot")
            elif entry[0] > level:
                verdict.errors.append(f"Rampage decoration level {entry[0]} does not fit a level-{level} Rampage slot")
            elif not entry[1]:
                verdict.errors.append("this Rampage decoration is limited to some weapon types; the weapon-type order is not decoded, so it is not written")
        return verdict
