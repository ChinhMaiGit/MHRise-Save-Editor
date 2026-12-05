"""Anomaly Research (AR) level <-> points, from the game's own point table (built at build-cache time, never shipped).

quest/randommystery/mysteryresearchpointtable.user.2 holds ranges (lower level, upper level, points per level).
The save keeps the CUMULATIVE points (a real slot: level 17 with 2046 points; the game's own LevelPoint list
puts level 17 at 1900..2049), so a level starts at the sum of the costs of all lower levels.
"""

FORMAT = 1


def extract(rows):
    """rows: dicts with _Lower, _Upper, _LimitPoint  ->  the compact rules dict (JSON-able)."""
    ranges = sorted([row["_Lower"], row["_Upper"], row["_LimitPoint"]] for row in rows)
    if not ranges or ranges[0][0] != 1:
        raise ValueError("the AR point table does not start at level 1")
    for before, after in zip(ranges, ranges[1:]):
        if after[0] != before[1] + 1:
            raise ValueError("the AR point table has a gap")
    return {"format": FORMAT, "ranges": ranges}


class Research:
    def __init__(self, data):
        self.ranges = data["ranges"]

    @property
    def max_level(self):
        return self.ranges[-1][1]

    def cost(self, level):
        """Points needed to go from `level` to `level + 1`."""
        for lower, upper, limit in self.ranges:
            if lower <= level <= upper:
                return limit
        raise ValueError(f"AR level {level} is outside 1..{self.max_level}")

    def points_at(self, level):
        """Cumulative points at which `level` begins (level 1 = 0)."""
        if not 1 <= level <= self.max_level:
            raise ValueError(f"AR level {level} is outside 1..{self.max_level}")
        return sum(self.cost(step) for step in range(1, level))
