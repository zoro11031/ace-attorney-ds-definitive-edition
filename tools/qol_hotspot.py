"""ARM9 patch data for asm/qol_hotspot.c."""

import struct

SOURCES = ("qol_hotspot.c",)

# (handler, table slots, hit test, message read check, cursor, message work)
GAMES = {
    "AGYE": (0x020593FC, (0x020B48F8,), 0x020353D8, 0x02023720, 0x020CDF24, 0x020CF4B4),
    "A2GE": (0x020577A8, (0x0209573C,), 0x02034FBC, 0x02024280, 0x020A9D10, 0x020AB1EC),
    # The compiler emitted one copy of the handler table per source file.
    "YG3E": (
        0x0204DD34,
        (0x020AB5D0, 0x020AC690, 0x020AC95C, 0x020ACB6C, 0x020ACBFC, 0x020ACCA4,
         0x020ADF28, 0x020B1C5C, 0x020B2168, 0x020B255C, 0x020B2B7C, 0x020B6EEC),
        0x020345C0, 0x02025180, 0x020BC530, 0x020BEDB4,
    ),
}


def defines(code: str) -> dict[str, int]:
    names = ("ORIG_EXAMINE_MENU", None, "HIT_TEST_ADDR", "MESSAGE_READ_ADDR", "EXAMINE_CURSOR_ADDR", "MESSAGE_WORK_ADDR")
    return {name: value for name, value in zip(names, GAMES[code]) if name}


def patches(code: str, syms: dict[str, int]) -> list[tuple[int, bytes, bytes]]:
    handler, slots = GAMES[code][:2]
    word = lambda value: struct.pack("<I", value)
    return [(slot, word(handler), word(syms["qol_examine_menu"])) for slot in slots]
