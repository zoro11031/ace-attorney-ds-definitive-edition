"""ARM9 patch data for asm/qol_backlog.c."""

import struct

SOURCES = ("qol_backlog.c",)

# "call" is the instruction that calls "DRAW_CHAR_ADDR" from the message update.
# The offsets are absolute positions in the source that READ_DATA_BIN_ADDR reads.
GAMES = {
    "AGYE": {
        "call": 0x02024C1C, "DRAW_CHAR_ADDR": 0x020245B8, "READ_DATA_BIN_ADDR": 0x020209F8,
        "FONT_LATIN_OFFSET": 0x01BFC374, "FONT_OFFSET": 0x01BCB374, "NAME_TAGS_OFFSET": 0x01A87454,
        "OS_WAIT_IRQ_ADDR": 0x02004614, "READ_KEYS_ADDR": 0x02018068, "READ_TOUCH_ADDR": 0x02036C80,
        "SOUND_MAIN_ADDR": 0x0205E2C8,
    },
    "A2GE": {
        "call": 0x02025604, "DRAW_CHAR_ADDR": 0x02024F68, "READ_DATA_BIN_ADDR": 0x0202143C,
        "FONT_LATIN_OFFSET": 0x00120CA4, "FONT_OFFSET": 0x000F3CA4, "NAME_TAGS_OFFSET": 0x00014778,
        "OS_WAIT_IRQ_ADDR": 0x02004120, "READ_KEYS_ADDR": 0x02017DB0, "READ_TOUCH_ADDR": 0x02037024,
        "SOUND_MAIN_ADDR": 0x0205C5AC,
    },
    "YG3E": {
        "call": 0x020236F0, "DRAW_CHAR_ADDR": 0x020239BC, "READ_DATA_BIN_ADDR": 0x0201F62C,
        "FONT_LATIN_OFFSET": 0x00058920, "FONT_OFFSET": 0x00027920, "NAME_TAGS_OFFSET": 0x0000E360,
        "OS_WAIT_IRQ_ADDR": 0x0200413C, "READ_KEYS_ADDR": 0x020178B0, "READ_TOUCH_ADDR": 0x02034FC0,
        "SOUND_MAIN_ADDR": 0x0205E5A0, "SPEAKER_TAGS_ADDR": 0x020AB6C8, "TEST_FLAG_ADDR": 0x020194CC,
    },
}


def _bl(src: int, dst: int) -> bytes:
    return struct.pack("<I", 0xEB000000 | ((dst - src - 8) >> 2) & 0xFFFFFF)


def defines(code: str) -> dict[str, int]:
    return {name: value for name, value in GAMES[code].items() if name != "call"}


def patches(code: str, syms: dict[str, int]) -> list[tuple[int, bytes, bytes]]:
    game = GAMES[code]
    return [(game["call"], _bl(game["call"], game["DRAW_CHAR_ADDR"]), _bl(game["call"], syms["qol_backlog_char"]))]
