"""Made-up augmentation rule tables for tests (never real game values)."""

ARMOR = 0x0C100001  # fixture entry 1 (armor)
WEAPON = 0x08100000  # fixture entry 0 (weapon, unlocked ids 11, 12, 21, 49)


def base_row(table, row_id, category, level, cost, values, lots):
    return {
        "_TableNo": table, "_Id": row_id, "_CategoryId": category, "_Lv": level, "_Cost": cost,
        "_ValueTable": list(values) + [0] * (20 - len(values)), "_LotTable": list(lots) + [0] * (20 - len(lots)),
    }


def tables():
    base = [
        base_row(1, 69, 13, 1, 1, [1], [100]),
        base_row(1, 73, 13, 3, 3, [2, 3, 4], [30, 50, 20]),
        base_row(1, 76, 13, 10, 10, [8, 10, 12], [30, 50, 20]),
        base_row(1, 59, 13, 3, -3, [-6], [100]),
        base_row(1, 70, 13, 2, 2, [1], [100]),
        base_row(1, 91, 15, 3, 0, [-7], [100]),
        base_row(1, 144, 20, 3, 3, [1], [100]),
        base_row(1, 145, 20, 6, 6, [1], [100]),
        base_row(1, 95, 19, 6, 6, [1], [100]),
        base_row(1, 149, 20, 10, -10, [-1], [100]),
        base_row(2, 11, 2, 1, 3, [5], [100]),
        base_row(2, 12, 2, 2, 6, [10], [100]),
        base_row(2, 21, 3, 1, 1, [3], [100]),
        base_row(2, 22, 3, 2, 2, [6], [100]),
        base_row(2, 49, 7, 1, 0, [1], [100]),
    ]
    return {
        "base": base,
        "armor_lot": [{"_TableNo": 1, "_CategoryId": c, "_Id": i, "_LotNum": n} for c, i, n in (
            (13, 69, 20), (13, 73, 20), (13, 76, 10), (13, 59, 10), (13, 70, 0), (15, 91, 20), (19, 95, 5), (20, 144, 30), (20, 145, 20), (20, 149, 10))],
        "weptable": [{"_TableNo": 2, "_CategoryId": 2, "_IdTable": [11, 12, 0, 0, 0, 0, 0, 0]},
                     {"_TableNo": 2, "_CategoryId": 3, "_IdTable": [21, 22, 0, 0, 0, 0, 0, 0]},
                     {"_TableNo": 2, "_CategoryId": 7, "_IdTable": [49, 0, 0, 0, 0, 0, 0, 0]}],
        "skill_detail": [{"_SkillId": 5, "_Cost": 3}, {"_SkillId": 6, "_Cost": 6}],
        "armor": [{"_Id": ARMOR, "_CustomTableNo": 1, "_CustomCost": 10, "_SkillList": [5, 0, 0, 0, 0]},
                  {"_Id": 0x0C100003, "_CustomTableNo": 0, "_CustomCost": 0, "_SkillList": [0] * 5}],
        "weapon": [{"_Id": WEAPON, "_CustomTableNo": 2, "_CustomCost": 3, "_HyakuryuSlotNumList": [0, 0, 1], "_HyakuryuSkillIdList": [1, 10, 0]}],
        "ramp_deco": [{"_Id": 1048577, "_SlotType": 2, "_WeaponEquipFlag": [True] * 14},
                      {"_Id": 1048578, "_SlotType": 3, "_WeaponEquipFlag": [True] * 14},
                      {"_Id": 1048579, "_SlotType": 1, "_WeaponEquipFlag": [True] + [False] * 13}],
    }
