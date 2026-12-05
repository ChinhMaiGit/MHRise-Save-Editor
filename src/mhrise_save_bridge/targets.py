"""Scalar edit targets: one logical value and EVERY copy of it the game keeps.

``slot`` paths live in the character file (data00<N>Slot.bin); ``system`` paths in data00-1.bin,
where ``{i}`` is the zero-based slot index. ``match_old`` string copies are only rewritten when
they equal the old value (arena records also carry other hunters' names).
"""

from dataclasses import dataclass, field

DATA = "snow.data.DataManager.SaveDataParent._Data1"
LOAD = "snow.LoadInfoData._HunterArray[{i}]"
CARD = "snow.GuildCardManager.GuildCardSaveData.MyData"
PROGRESS = "snow.progress.ProgressSaveData"
RECORD = "snow.HunterRecordManager.HunterReocrdSaveData"
EQUIP = CARD + ".EquipStatusParam"
SNAP = "snow.telemetry.SnapshotSaveData._Snapshot"


@dataclass
class Target:
    name: str
    kind: str  # "int" | "float" | "string"
    low: float | None = None
    high: float | None = None
    source: str = ""  # slot path read as the current value
    slot: list = field(default_factory = list)
    system: list = field(default_factory = list)
    slot_match_old: list = field(default_factory = list)  # path regexes, string copies
    help: str = ""
    source_system: str = ""  # system-file path read as the current value (system-only targets)
    derived: list = field(default_factory = list)  # [(slot paths, rule name)]: values computed from the new value
    requires: list = field(default_factory = list)  # slot paths that must be True (feature unlocked) or the edit is refused


TARGETS = {
    target.name: target
    for target in (
        Target(
            name = "zenny",
            kind = "int",
            low = 0,
            high = 999_999_999,
            source = f"{DATA}._HandMoney._Value",
            slot = [
                f"{DATA}._HandMoney._Value",
                f"{SNAP}.zenny",
            ],
            system = [f"{LOAD}._HandMoney"],
            help = "money in the pouch (cap 999,999,999 is the game's; unproven here)",
        ),
        Target(
            name = "village-points",
            kind = "int",
            low = 0,
            high = 99_999_999,
            source = f"{DATA}._VillagePointData._Point",
            slot = [f"{DATA}._VillagePointData._Point"],
            help = "village points",
        ),
        Target(
            name = "hr",
            kind = "int",
            low = 1,
            high = 999,
            source = f"{PROGRESS}._HunterRank",
            slot = [
                f"{PROGRESS}._HunterRank",
                f"{CARD}.HunterRank",
                f"{CARD}.EquipStatusParam.rank",
            ],
            system = [f"{LOAD}._HunterRank"],
            help = "Hunter Rank",
        ),
        Target(
            name = "hr-points",
            kind = "int",
            low = 0,
            high = 4_294_967_295,
            source = f"{PROGRESS}._HunterRankPoint",
            slot = [
                f"{PROGRESS}._HunterRankPoint",
                f"{CARD}.EquipStatusParam.rankPoint",
            ],
            help = "Hunter Rank points",
        ),
        Target(
            name = "mr",
            kind = "int",
            low = 0,
            high = 999,
            source = f"{PROGRESS}._MasterRank",
            slot = [
                f"{PROGRESS}._MasterRank",
                f"{CARD}._MasterRank",
                f"{CARD}.EquipStatusParam.rankMR",
            ],
            system = [f"{LOAD}._MasterRank"],
            help = "Master Rank",
        ),
        Target(
            name = "mr-points",
            kind = "int",
            low = 0,
            high = 4_294_967_295,
            source = f"{PROGRESS}._MasterRankPoint",
            slot = [
                f"{PROGRESS}._MasterRankPoint",
                f"{CARD}.EquipStatusParam.rankPointMR",
            ],
            help = "Master Rank points",
        ),
        Target(
            name = "name",
            kind = "string",
            source = f"{CARD}.HunterName",
            slot = [
                f"{CARD}.HunterName",
                f"{CARD}.EquipStatusParam.name",
            ],
            system = [f"{LOAD}._HunterName"],
            slot_match_old = [
                r"^snow\.GuildCardManager\.GuildCardSaveData\.MyData\.ArenaRecordInfo(MR)?\[\d+\]\.hunterName\d\[\d+\]$",
            ],
            help = "hunter name (card, arena records, slot summary)",
        ),
        Target(
            name = "playtime",
            kind = "float",
            low = 0,
            high = 3.0e9,
            source = f"{RECORD}.PlayTimeD",
            slot = [
                f"{RECORD}.PlayTimeD",
                f"{CARD}.PlayTimeD",
            ],
            system = [f"{LOAD}._PlayTimeD"],
            help = "play time in seconds",
        ),
        Target(
            name = "ar",
            kind = "int",
            low = 1,
            high = 300,
            source = f"{PROGRESS}._MysteryResearchLevel",
            slot = [
                f"{PROGRESS}._MysteryResearchLevel",
                f"{EQUIP}.MysteryResearchLevel",
            ],
            derived = [
                ([f"{PROGRESS}._MysteryResearchPoint", f"{EQUIP}.MysteryResearchPoint"], "ar-points"),
            ],
            requires = [
                f"{CARD}.isMysteryQuestUnlocked",
                f"{EQUIP}.isMysteryResearchQuestOpen",
            ],
            help = "Anomaly Research level (Sunbreak); the cumulative AR points are set to the start of that level. "
                   "Needs the game-data cache (build-cache) for the point table; refused on a character that has not unlocked AR",
        ),
        Target(
            name = "charaedit-used",
            kind = "int",
            low = -99,
            high = 9999,
            source_system = "snow.DlcManager.SystemSave._UseCharaMakeTicketCount",
            system = ["snow.DlcManager.SystemSave._UseCharaMakeTicketCount"],
            help = "Character Edit Vouchers USED (account-wide counter in data00-1; vouchers left = owned - used). "
                   "Below 0 = extra vouchers: UNPROVEN, the game may clamp it",
        ),
    )
}
