"""Charm rules from the game's own Melding tables (built at build-cache time, never shipped).

The tables live in data/define/lobby/facility/alchemy/ (see docs/melding-tables.md for every field):

- alchemyplskilltable: one row per (skill, pattern): grade + the level lists a skill can roll as first / second skill
- slotnumtable: probability of slot size 0..4 for slot 1 / 2 / 3, by (grade of skill 1, grade of skill 2), one table per pattern
- mysteryslotnumtable: the 15 slot layouts of the Sunbreak charms (rarity codes 15-17)
- gradeworthtable / slotworthtable / raretypetable: worth points per skill grade / slot size, and worth -> rarity type

What "legal" means here: the charm could come out of a melding of one pattern (all of its skill levels and its
slot layout possible with a probability above 0). Patterns 0-4 make rarity codes 0-6 (R1-R7), patterns 10 and 11
make the Sunbreak codes 15-17. Two checks are fitted to the user's own charms, not read from a table (see docs).
"""

import itertools

LOW_PATTERNS = (0, 1, 2, 3, 4)
HIGH_PATTERNS = (10, 11)
LOW_CODES = (0, 1, 2, 3, 4, 5, 6)
HIGH_CODES = (15, 16, 17)
NO_SECOND_GRADE = 4
MAX_SIZE = 4
MYSTERY_CODE_LIMITS = ((5, 15), (7, 16), (99, 17))  # mystery worth sum <= limit -> code (fitted, 70 of 70 real charms)
FORMAT = 1


def _levels(rates):
    return [index + 1 for index, rate in enumerate(rates) if rate]


def extract(tables):
    """tables: {"skill": rows, "pattern": rows, "slot": (skill_params, slot_groups), "mystery": rows,
    "gradeworth": rows, "slotworth": rows, "raretype": rows}  ->  the compact rules dict (JSON-able)."""
    skills = {}
    for row in tables["skill"]:
        pattern = row["_Patturn"]
        if pattern not in LOW_PATTERNS + HIGH_PATTERNS:
            continue
        entry = skills.setdefault(str(row["_SkillId"]), {"grade": row["_Grade"], "pat": {}})
        first = _levels(row["_Skill1RateList"])
        second = _levels(row["_Skill2RateList"])
        if first or second:
            entry["pat"][str(pattern)] = [first, second]
    skill_params, groups = tables["slot"]
    slot = {}
    for pattern in LOW_PATTERNS:
        table = {}
        for group_index, group in enumerate(groups):
            for param in group:
                key = f"{param['_Skill1Grade']},{param['_Skill2Grade']}"
                table.setdefault(key, [None, None, None])[group_index] = param[f"_Table{pattern}ProbabilityList"]
        slot[str(pattern)] = table
    return {
        "format": FORMAT,
        "skills": skills,
        "slot": slot,
        "mystery": [[list(row["_SlotLv"]), row["_MysteryWorth"]] for row in tables["mystery"]],
        "gradepoint": [row["_GradePoint"] for row in tables["gradeworth"]],
        "slotworth": [row["_WorthPoint"] for row in tables["slotworth"]],
        "raretype": {str(row["_WorthPoint"]): row["_RareTypeList"][0] for row in tables["raretype"]},
        "mystery_worth": {
            str(row["_SkillId"]): [row["_Skill1MysteryWorth"], row["_Skill2MysteryWorth"]]
            for row in tables["skill"] if row["_Patturn"] == HIGH_PATTERNS[0]
        },
    }


def _pad(sizes):
    return (list(sizes) + [0, 0, 0])[:3]


class Melding:
    """Legality questions answered from the rules dict; check() returns human reasons."""

    def __init__(self, data):
        self.data = data

    @property
    def codes(self):
        return LOW_CODES + HIGH_CODES

    def knows(self, code):
        return code in self.codes

    def _patterns(self, code):
        return LOW_PATTERNS if code in LOW_CODES else HIGH_PATTERNS

    def grade(self, skill_id):
        entry = self.data["skills"].get(str(skill_id))
        return entry["grade"] if entry else None

    def skill_levels(self, code, skill_id, position):
        """Levels this skill can have as first (0) / second (1) skill for the rarity code (union over patterns)."""
        entry = self.data["skills"].get(str(skill_id))
        found = set()
        if entry:
            for pattern in self._patterns(code):
                rates = entry["pat"].get(str(pattern))
                if rates:
                    found.update(rates[position])
        return sorted(found)

    def skills(self, code, position):
        """Skills offered for the rarity: they roll in its patterns and are not worth more than the rarity alone."""
        return sorted(
            int(skill_id) for skill_id in self.data["skills"]
            if self.skill_levels(code = code, skill_id = int(skill_id), position = position)
            and (code in HIGH_CODES or self._worth_floor(skills = [int(skill_id)], sizes = []) <= code)
        )

    def second_required(self, code):
        return code in HIGH_CODES

    def _slot_ok(self, pattern, grades, sizes):
        table = self.data["slot"][str(pattern)].get(f"{grades[0]},{grades[1]}")
        if table is None:
            return False
        for size, probabilities in zip(_pad(sizes), table):
            if size >= len(probabilities) or not probabilities[size]:
                return False
        return True

    def mystery_layouts(self):
        return {tuple(sizes): worth for sizes, worth in self.data["mystery"]}

    def _worth_floor(self, skills, sizes):
        points = sum(self.data["gradepoint"][self.grade(skill_id = skill)] for skill in skills if skill)
        points += sum(self.data["slotworth"][min(size, MAX_SIZE)] for size in sizes)
        table = self.data["raretype"]
        return table[str(min(points, max(int(key) for key in table)))]

    def mystery_code(self, skills, levels, sizes):
        """The Sunbreak rarity code a charm's skill + slot mystery worth lands on (fitted thresholds)."""
        worth = self.data["mystery_worth"]
        total = self.mystery_layouts().get(tuple(_pad(sizes)))
        if total is None:
            return None
        for position in range(2):
            skill = skills[position]
            if skill:
                rates = worth.get(str(skill))
                if rates is None or not 1 <= levels[position] <= len(rates[position]):
                    return None
                total += rates[position][levels[position] - 1]
        for limit, code in MYSTERY_CODE_LIMITS:
            if total <= limit:
                return code
        return None

    def check(self, code, skills, levels, sizes):
        """[reason, ...] why this charm cannot come out of the game's melding; [] = legal."""
        reasons = []
        sizes = sorted(sizes, reverse = True)
        if not self.knows(code = code):
            return [f"rarity code {code} has no melding rule (only R1-R7 and the Sunbreak codes 15-17 do)"]
        for position in range(2):
            skill = skills[position]
            if not skill:
                continue
            where = ("first", "second")[position]
            if self.grade(skill_id = skill) is None:
                reasons.append(f"skill #{skill} is not a melding skill")
                continue
            allowed = self.skill_levels(code = code, skill_id = skill, position = position)
            if levels[position] not in allowed:
                reasons.append(
                    f"skill #{skill} as the {where} skill cannot have Lv{levels[position]} on this rarity "
                    f"(possible: {', '.join(f'Lv{level}' for level in allowed) or 'none'})"
                )
        if reasons:
            return reasons
        if code in HIGH_CODES and not skills[1]:
            reasons.append("Sunbreak charms always have two skills")
        if len(sizes) > 3 or any(size > MAX_SIZE for size in sizes):
            return reasons + ["at most 3 slots of size 1-4"]
        grades = (self.grade(skill_id = skills[0]), self.grade(skill_id = skills[1]) if skills[1] else NO_SECOND_GRADE)
        if code in LOW_CODES:
            fitting = [
                pattern for pattern in LOW_PATTERNS
                if self._both_ok(pattern = pattern, skills = skills, levels = levels, grades = grades, sizes = sizes)
            ]
            if not fitting:
                reasons.append(self._why_low(skills = skills, levels = levels, grades = grades, sizes = sizes))
            floor = self._worth_floor(skills = skills, sizes = sizes)
            if floor > code:
                reasons.append(f"these skills + slots are worth at least rarity code {floor} (R{floor + 1}), not R{code + 1}")
        else:
            fitting = [
                pattern for pattern in HIGH_PATTERNS
                if self._skills_ok(pattern = pattern, skills = skills, levels = levels)
            ]
            if not fitting:
                reasons.append("no Sunbreak melding pattern gives this skill pair at these levels")
            if tuple(_pad(sizes)) not in self.mystery_layouts():
                reasons.append(f"slots {'-'.join(map(str, sizes)) or 'none'} are not a Sunbreak slot layout")
            else:
                expected = self.mystery_code(skills = skills, levels = levels, sizes = sizes)
                if expected is not None and expected != code:
                    reasons.append(f"the skill + slot mystery worth of this charm gives code {expected}, not {code}")
        return reasons

    def _skills_ok(self, pattern, skills, levels):
        for position in range(2):
            if not skills[position]:
                continue
            rates = self.data["skills"].get(str(skills[position]), {"pat": {}})["pat"].get(str(pattern))
            if not rates or levels[position] not in rates[position]:
                return False
        return True

    def _both_ok(self, pattern, skills, levels, grades, sizes):
        return self._skills_ok(pattern = pattern, skills = skills, levels = levels) and self._slot_ok(
            pattern = pattern, grades = grades, sizes = sizes,
        )

    def _why_low(self, skills, levels, grades, sizes):
        skills_fit = [pattern for pattern in LOW_PATTERNS if self._skills_ok(pattern = pattern, skills = skills, levels = levels)]
        if not skills_fit:
            return "no melding pattern gives this skill pair at these levels"
        return (
            f"slots {'-'.join(map(str, sizes)) or 'none'} cannot come out together with these skills "
            f"(grades {grades[0]}/{grades[1]}) in the patterns that give the skills"
        )

    def slot_layouts(self, code, skills, levels):
        """Every slot layout (descending sizes) that is legal for these skills (rarity floor included)."""
        if code in HIGH_CODES:
            return [
                [size for size in layout if size]
                for layout in sorted(self.mystery_layouts(), reverse = True)
                if not self.check(code = code, skills = skills, levels = levels, sizes = [s for s in layout if s])
            ]
        found = []
        for combo in itertools.combinations_with_replacement(range(MAX_SIZE, -1, -1), 3):
            sizes = [size for size in combo if size]
            if not self.check(code = code, skills = skills, levels = levels, sizes = sizes):
                found.append(sizes)
        return found
