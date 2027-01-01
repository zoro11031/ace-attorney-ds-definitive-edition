"""ARM9 patch data for asm/qol_save.c."""

import struct

SOURCES = ("qol_save.c",)

# Table of save prompt states (g_main + 9), the states 3, 4, 6, and 7 in it, the function that
# returns the message work of the prompt, and the function that starts a message
GAMES = {
    "AGYE": (0x020B41FC, 0x02027618, 0x0202725C, 0x02027084, 0x02027020, 0x020250CC, 0x020250B4),
    "A2GE": (0x02095214, 0x0202814C, 0x02027CD0, 0x02027B18, 0x02027ABC, 0x02025A80, 0x02025A68),
    "YG3E": (0x020AC6D4, 0x02026EB4, 0x02027124, 0x0202772C, 0x02027824, 0x020231D8, 0x020231FC),
}


# Save slot: RAM buffer, offset of an unused word, offsets of the slots on the card (table),
# function that returns the current slot, flags for a save in the middle of a chapter, function
# that reads the flag, function that writes the checksum, and its call when the game saves
SLOTS = {
    "AGYE": (0x022735FC, 0x3F2C, 0x020AAAB0, 0x020287D0, 0x022735FA, 0x02028798, 0x0202829C, 0x020285BC),
    "A2GE": (0x02254ED4, 0x405C, 0x0208C2F4, 0x02029314, 0x02254ED2, 0x020292DC, 0x02028CE0, 0x02029024),
    "YG3E": (0x0225E5A8, 0x4384, 0x020A1E28, 0x02025D7C, 0x0225E5A0, 0x02025DC0, 0x0202634C, 0x02026098),
}


def _branch(src: int, dst: int, link: bool) -> bytes:
    return struct.pack("<I", (0xEB000000 if link else 0xEA000000) | ((dst - src - 8) >> 2) & 0xFFFFFF)


def defines(code: str) -> dict[str, int]:
    _, ask, leave, retry, done, message, start = GAMES[code]
    buffer, tag, offsets, get_slot, mid_chapter, _, checksum, _ = SLOTS[code]
    return {
        "ORIG_SAVE_ASK_ADDR": ask,
        "ORIG_SAVE_EXIT_ADDR": leave,
        "SAVE_RETRY_ADDR": retry,
        "ORIG_SAVE_DONE_ADDR": done,
        "PROMPT_MESSAGE_ADDR": message,
        "START_MESSAGE_ADDR": start,
        "SLOT_BUFFER_ADDR": buffer,
        "SCRIPT_TAG_OFF": tag,
        "SLOT_OFFSETS_ADDR": offsets,
        "GET_SLOT_ADDR": get_slot,
        "MID_CHAPTER_ADDR": mid_chapter,
        "SLOT_CHECKSUM_ADDR": checksum,
    }


def patches(code: str, syms: dict[str, int]) -> list[tuple[int, bytes, bytes]]:
    states, ask, leave, _, done, _, _ = GAMES[code]
    _, _, _, _, _, read_flag, checksum, checksum_call = SLOTS[code]
    word = lambda value: struct.pack("<I", value)
    first_instruction = {"AGYE": 0xE59F000C, "A2GE": 0xE59F000C, "YG3E": 0xE59F0014}[code]  # ldr r0, [pc, ...]
    return [
        (states + 3 * 4, word(ask), word(syms["qol_save_ask"])),
        (states + 4 * 4, word(leave), word(syms["qol_save_exit"])),
        (states + 7 * 4, word(done), word(syms["qol_save_done"])),
        (checksum_call, _branch(checksum_call, checksum, True), _branch(checksum_call, syms["qol_save_checksum"], True)),
        (read_flag, word(first_instruction), _branch(read_flag, syms["qol_saved_mid_chapter"], False)),
    ]
