"""ARM9 patch data for asm/qol_save.c."""

import struct

SOURCES = ("qol_save.c",)

# (handler of save prompt state 4, its table slot, menu handler after Yes, its table slot, menu handler after No)
GAMES = {
    "AGYE": (0x0202725C, 0x020B420C, 0x02046BC4, 0x020BBC20, 0x02047164),
    "A2GE": (0x02027CD0, 0x02095224, 0x02043084, 0x02099864, 0x020436E0),
    "YG3E": (0x02027124, 0x020AC6E4, 0x02044964, 0x020B1D30, 0x02044664),
}


def defines(code: str) -> dict[str, int]:
    save_exit, _, yes_menu, _, no_menu = GAMES[code]
    return {"ORIG_SAVE_EXIT_ADDR": save_exit, "ORIG_SAVE_YES_MENU_ADDR": yes_menu, "SAVE_NO_MENU_ADDR": no_menu}


def patches(code: str, syms: dict[str, int]) -> list[tuple[int, bytes, bytes]]:
    save_exit, exit_slot, yes_menu, yes_slot, _ = GAMES[code]
    word = lambda value: struct.pack("<I", value)
    return [
        (exit_slot, word(save_exit), word(syms["qol_save_exit"])),
        (yes_slot, word(yes_menu), word(syms["qol_save_yes_menu"])),
    ]
