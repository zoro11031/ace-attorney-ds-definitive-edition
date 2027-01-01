"""ARM9 patch data for asm/qol_save.c."""

import struct

SOURCES = ("qol_save.c",)

# (handler of save prompt state 4, its table slot, menu handler after Yes, its table slot, menu handler after No)
GAMES = {
    "AGYE": (0x0202725C, 0x020B420C, 0x02046BC4, 0x020BBC20, 0x02047164),
    "A2GE": (0x02027CD0, 0x02095224, 0x02043084, 0x02099864, 0x020436E0),
    "YG3E": (0x02027124, 0x020AC6E4, 0x02044964, 0x020B1D30, 0x02044664),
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
    save_exit, _, yes_menu, _, no_menu = GAMES[code]
    buffer, tag, offsets, get_slot, mid_chapter, _, checksum, _ = SLOTS[code]
    return {
        "ORIG_SAVE_EXIT_ADDR": save_exit,
        "ORIG_SAVE_YES_MENU_ADDR": yes_menu,
        "SAVE_NO_MENU_ADDR": no_menu,
        "SLOT_BUFFER_ADDR": buffer,
        "SCRIPT_TAG_OFF": tag,
        "SLOT_OFFSETS_ADDR": offsets,
        "GET_SLOT_ADDR": get_slot,
        "MID_CHAPTER_ADDR": mid_chapter,
        "SLOT_CHECKSUM_ADDR": checksum,
    }


def patches(code: str, syms: dict[str, int]) -> list[tuple[int, bytes, bytes]]:
    save_exit, exit_slot, yes_menu, yes_slot, _ = GAMES[code]
    _, _, _, _, _, read_flag, checksum, checksum_call = SLOTS[code]
    word = lambda value: struct.pack("<I", value)
    first_instruction = {"AGYE": 0xE59F000C, "A2GE": 0xE59F000C, "YG3E": 0xE59F0014}[code]  # ldr r0, [pc, ...]
    return [
        (exit_slot, word(save_exit), word(syms["qol_save_exit"])),
        (yes_slot, word(yes_menu), word(syms["qol_save_yes_menu"])),
        (checksum_call, _branch(checksum_call, checksum, True), _branch(checksum_call, syms["qol_save_checksum"], True)),
        (read_flag, word(first_instruction), _branch(read_flag, syms["qol_saved_mid_chapter"], False)),
    ]
