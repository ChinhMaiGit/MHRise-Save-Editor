"""Synthetic saves: tiny class streams with the real class/field hashes and invented values."""

from pathlib import Path

from mhrise_save_bridge import (
    container,
    names,
    stream,
)
from mhrise_save_bridge.constants import PC_STREAM_ORIGIN

FAKE_STEAM_ID64 = 76561197960265728 + 123456789  # invented account
CURVE = 0
FAKE_NAME = "Tester"
SCALAR_CODE = 8
USED_ITEMS = 20
USED_DECOS = 5
USED_EQUIP = 12
EQUIP_HOLE = 4  # a used-looking index that is empty: real saves have holes


def _field(name, code, value):
    return [
        names.hash_name(name = name),
        code,
        value,
    ]


def s32(name, value):
    return _field(
        name = name,
        code = SCALAR_CODE,
        value = (4, value.to_bytes(4, "little", signed = True)),
    )


def u32(name, value):
    return _field(
        name = name,
        code = SCALAR_CODE,
        value = (4, value.to_bytes(4, "little")),
    )


def uint_scalar(name, value, size):
    return _field(
        name = name,
        code = SCALAR_CODE,
        value = (size, value.to_bytes(size, "little")),
    )


def s64(name, value):
    return _field(
        name = name,
        code = SCALAR_CODE,
        value = (8, value.to_bytes(8, "little", signed = True)),
    )


def f64(name, value):
    import struct

    return _field(
        name = name,
        code = SCALAR_CODE,
        value = (8, struct.pack("<d", value)),
    )


def guid(name, value):
    return _field(
        name = name,
        code = 0x10,
        value = (16, value),
    )


def text(name, value):
    return _field(
        name = name,
        code = 0x0F,
        value = value.encode("utf-16-le"),
    )


def cls(class_name, *fields):
    return (
        names.hash_name(name = class_name),
        list(fields),
    )


def obj(name, value):
    return _field(
        name = name,
        code = 0x11,
        value = value,
    )


def class_array(name, items):
    return _field(
        name = name,
        code = -1,
        value = {
            "mt": 0x11,
            "ms": 0,
            "at": 1,
            "hashes": None,
            "vals": items,
        },
    )


def text_array(name, values):
    return _field(
        name = name,
        code = -1,
        value = {
            "mt": 0x0F,
            "ms": 0,
            "at": 0,
            "hashes": None,
            "vals": [v.encode("utf-16-le") for v in values],
        },
    )


def s32_array(name, values):
    return _field(
        name = name,
        code = -1,
        value = {
            "mt": SCALAR_CODE,
            "ms": 4,
            "at": 0,
            "hashes": None,
            "vals": [v.to_bytes(4, "little", signed = True) for v in values],
        },
    )


def uint_array(name, values, size):
    return _field(
        name = name,
        code = -1,
        value = {
            "mt": SCALAR_CODE,
            "ms": size,
            "at": 0,
            "hashes": None,
            "vals": [v.to_bytes(size, "little") for v in values],
        },
    )


def bool_(name, value):
    return _field(
        name = name,
        code = SCALAR_CODE,
        value = (1, bytes([int(value)])),
    )


def equip_entry(index):
    """Plain gear: weapons at even indexes, armor at odd ones, nothing at EQUIP_HOLE and beyond USED_EQUIP."""
    if index >= USED_EQUIP or index == EQUIP_HOLE:
        id_type, id_val = 0, 0
    elif index == USED_EQUIP - 1:
        id_type, id_val = 3, 0x10100000 + index
    elif index % 2 == 0:
        id_type, id_val = 1, 0x08100000 + index
    else:
        id_type, id_val = 2, 0x0C100000 + index
    return cls(
        "snow.data.EquipmentInventoryData",
        s32(name = "_IdType", value = id_type),
        s32(name = "_IdVal", value = id_val),
        bool_(name = "_IsSetGuildCard", value = index == 1),
        s32(name = "_PairInsectInventoryIndex", value = -1),
        s32(name = "_BuildupPoint", value = 0),
        bool_(name = "_IsLock", value = False),
        s32_array(name = "_DecoIdList", values = [7, 0, 0] if index == 3 else [0, 0, 0]),
        s32(name = "_HyakuryuDecoId", value = 0),
        bool_(name = "_CustomEnable", value = index in (0, 1)),
        s32(name = "_CustomCount", value = 0),
        uint_array(name = "_CustomOpenIdArray", values = [11, 12, 21, 49] if index == 0 else [], size = 2),
        class_array(name = "_CustomBuildup", items = [
            cls(
                "snow.data.EquipmentInventoryData.CustomBuildupResult",
                uint_scalar(name = "_Id", value = 0, size = 2),
                u32(name = "_ValueIndex", value = 0),
                uint_scalar(name = "_SkillId", value = 0, size = 1),
            )
            for _ in range(7)
        ]),
        s32_array(name = "_HyakuryuSkillIdList", values = [0] * 6),
        uint_array(name = "_TalismanSkillIdList", values = [1, 2] if id_type == 3 else [0, 0], size = 1),
        uint_array(name = "_TalismanSkillLvList", values = [1, 1] if id_type == 3 else [0, 0], size = 4),
        uint_array(name = "_TalismanDecoSlotNumList", values = [0, 1, 0, 0, 0], size = 4),
    )


def pack_links(indexes):
    return indexes + [-1] * (8 - len(indexes))


def entry(native, value):
    return (native, value)


def slot_entries(hr = 100, mr = 10, zenny = 5000, points = 700, name = FAKE_NAME, playtime = 1000.5):
    card = cls(
        "snow.data.GuildCardData",
        text(
            name = "HunterName",
            value = name,
        ),
        u32(
            name = "HunterRank",
            value = hr,
        ),
        u32(
            name = "_MasterRank",
            value = mr,
        ),
        f64(
            name = "PlayTimeD",
            value = playtime,
        ),
        bool_(
            name = "isMysteryQuestUnlocked",
            value = True,
        ),
        guid(
            name = "GuildCardID",
            value = bytes(range(16)),
        ),
        obj(
            name = "EquipStatusParam",
            value = cls(
            "snow.gui.define.EquipStatusParam",
            text(
                name = "name",
                value = name,
            ),
            s32(
                name = "rank",
                value = hr,
            ),
            u32(
                name = "rankPoint",
                value = 1234,
            ),
            s32(
                name = "rankMR",
                value = mr,
            ),
            u32(
                name = "rankPointMR",
                value = 99,
            ),
            s32(
                name = "MysteryResearchLevel",
                value = 17,
            ),
            u32(
                name = "MysteryResearchPoint",
                value = 2046,
            ),
            bool_(
                name = "isMysteryResearchQuestOpen",
                value = True,
            ),
        ),
        ),
        class_array(
            name = "ArenaRecordInfo",
            items = [
            cls("snow.data.GuildCardData.ArenaRecord", text_array(
                name = "hunterName1",
                values = [name, "Other", name],
            )),
            cls("snow.data.GuildCardData.ArenaRecord", text_array(
                name = "hunterName1",
                values = [name, "", ""],
            )),
        ],
        ),
    )
    items = [
        cls(
            "snow.data.ItemInventoryData",
            obj(
                name = "_ItemCount",
                value = cls(
                "snow.data.ItemCount",
                u32(
                    name = "_Id",
                    value = 68157440 + index if index < USED_ITEMS else 67108864,
                ),
                s32(
                    name = "_Num",
                    value = index + 1 if index < USED_ITEMS else 0,
                ),
            ),
            ),
        )
        for index in range(1800)
    ]
    data1 = cls(
        "snow.data.DataManager.SaveData1",
        obj(
            name = "_HandMoney",
            value = cls("snow.data.HandMoney", s32(
            name = "_Value",
            value = zenny,
        ), u32(
            name = "_TotalAddedValue",
            value = 99999,
        )),
        ),
        obj(
            name = "_VillagePointData",
            value = cls("snow.data.VillagePoint", u32(
            name = "_Point",
            value = points,
        ), u32(
            name = "_TotalAddedPoint",
            value = 5,
        )),
        ),
        obj(
            name = "_ItemMySet",
            value = cls("snow.data.ItemMySet", class_array(
                name = "_MySetList",
                items = [cls("snow.data.PlItemPouchMySetData", class_array(
                    name = "_NormalCountList",
                    items = [cls("snow.data.ItemCount", u32(name = "_Id", value = 68157440 + 1), s32(name = "_Num", value = 5))],
                ), class_array(
                    name = "_BulletBottleCountList",
                    items = [],
                ))],
            )),
        ),
        class_array(
            name = "_PlDecoBoxInventoryDataList",
            items = [
                cls(
                    "snow.data.DecorationsInventoryData",
                    s32(name = "_Id", value = 10 + index if index < USED_DECOS else 0),
                    s32(name = "_Num", value = index + 1 if index < USED_DECOS else 0),
                )
                for index in range(300)
            ],
        ),
        obj(
            name = "_EquipBox",
            value = cls("snow.data.EquipBox", class_array(
                name = "_WeaponArmorInventoryList",
                items = [equip_entry(index = index) for index in range(5000)],
            )),
        ),
        obj(
            name = "_ItemBox",
            value = cls("snow.data.ItemBox", class_array(
                name = "_InventoryList",
                items = items,
            )),
        ),
    )
    return [
        entry(
            native = 1,
            value = cls(
            "snow.progress.ProgressSaveData",
            s32(
                name = "_HunterRank",
                value = hr,
            ),
            u32(
                name = "_HunterRankPoint",
                value = 1234,
            ),
            s32(
                name = "_MasterRank",
                value = mr,
            ),
            u32(
                name = "_MasterRankPoint",
                value = 99,
            ),
            s32(
                name = "_MysteryResearchLevel",
                value = 17,
            ),
            u32(
                name = "_MysteryResearchPoint",
                value = 2046,
            ),
            u32(
                name = "_Version",
                value = 3,
            ),
        ),
        ),
        entry(
            native = 2,
            value = cls("snow.GuildCardManager.GuildCardSaveData", obj(
            name = "MyData",
            value = card,
        )),
        ),
        entry(
            native = 3,
            value = cls(
            "snow.HunterRecordManager.HunterReocrdSaveData",
            f64(
                name = "PlayTimeD",
                value = playtime,
            ),
            guid(
                name = "HunterUniqueID",
                value = bytes(range(16)),
            ),
        ),
        ),
        entry(
            native = 4,
            value = cls("snow.data.DataManager.SaveDataParent", obj(
            name = "_Data1",
            value = data1,
        )),
        ),
        entry(
            native = 5,
            value = cls(
            "snow.telemetry.SnapshotSaveData",
            obj(
                name = "_Snapshot",
                value = cls("snow.telemetry.kpi.SnapshotProduct", s64(
                name = "zenny",
                value = zenny,
            )),
            ),
        ),
        ),
        entry(
            native = 6,
            value = cls("snow.data.SystemDataManager.SystemSaveData", guid(
            name = "_CharaConsistencyId",
            value = bytes(range(16, 32)),
        )),
        ),
        equip_manager_entry(),
        entry(
            native = 8,
            value = cls(
                "via.storage.saveService.SaveFileDetail",
                [0xBC922B61, 0x0F, "キャラスロット1".encode("utf-16-le")],
                [0x27945A5A, SCALAR_CODE, (4, (2).to_bytes(4, "little"))],
            ),
        ),
    ]


LINKS = [0, 1, 3, 5, 7, 9, 2, 11]  # weapon, 5 armor, weapon, talisman


def equip_manager_entry():
    return entry(
        native = 7,
        value = cls("snow.data.EquipDataManager.SaveDataParent", obj(
            name = "_Data1",
            value = cls(
                "snow.data.EquipDataManager.SaveData1",
                obj(
                    name = "_PlEquipPack",
                    value = cls("snow.equip.PlEquipPack", s32_array(name = "_InventoryIndexList", values = LINKS)),
                ),
                class_array(
                    name = "_PlEquipMySetList",
                    items = [
                        cls("snow.equip.PlEquipMySetData", s32_array(name = "_InventoryIndexList", values = LINKS)),
                        cls("snow.equip.PlEquipMySetData", s32_array(name = "_InventoryIndexList", values = pack_links([]))),
                    ],
                ),
            ),
        )),
    )


def system_entries(zenny = 5000, hr = 100, mr = 10, name = FAKE_NAME, playtime = 1000.5):
    def hunter(slot_name, slot_hr, slot_mr, slot_zenny, slot_play):
        return cls(
            "snow.LoadInfoSingleData",
            text(
                name = "_HunterName",
                value = slot_name,
            ),
            s32(
                name = "_HunterRank",
                value = slot_hr,
            ),
            s32(
                name = "_MasterRank",
                value = slot_mr,
            ),
            s32(
                name = "_HandMoney",
                value = slot_zenny,
            ),
            f64(
                name = "_PlayTimeD",
                value = slot_play,
            ),
            guid(
                name = "_CharaConsistencyId",
                value = bytes(range(16, 32)),
            ),
            s32(
                name = "_UseIndex",
                value = 1,
            ),
        )

    return [
        entry(
            native = 10,
            value = cls(
            "snow.LoadInfoData",
            class_array(
                name = "_HunterArray",
                items = [
                hunter(
                    slot_name = "Slot one",
                    slot_hr = 1,
                    slot_mr = 0,
                    slot_zenny = 1,
                    slot_play = 1.0,
                ),
                hunter(
                    slot_name = name,
                    slot_hr = hr,
                    slot_mr = mr,
                    slot_zenny = zenny,
                    slot_play = playtime,
                ),
                cls("snow.LoadInfoSingleData", s32(name = "_UseIndex", value = 2)),
            ],
            ),
        ),
        ),
        entry(
            native = 11,
            value = cls("snow.DlcManager.SystemSave", s32(name = "_UseCharaMakeTicketCount", value = 0)),
        ),
    ]


def write_save(path, entries):
    payload = stream.encode(
        entries = entries,
        origin = PC_STREAM_ORIGIN,
    )
    Path(path).write_bytes(container.pack_pc(
        payload = payload,
        steam_id64 = FAKE_STEAM_ID64,
        curve_index = CURVE,
    ))


def make_folder(directory, **values):
    """data00-1.bin + data002Slot.bin (slot 2 = the edited character)."""
    directory = Path(directory)
    directory.mkdir(
        parents = True,
        exist_ok = True,
    )
    write_save(
        path = directory / "data00-1.bin",
        entries = system_entries(**{key: value for key, value in values.items() if key != "points"}),
    )
    write_save(
        path = directory / "data002Slot.bin",
        entries = slot_entries(**values),
    )
    return directory
