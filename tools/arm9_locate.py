#!/usr/bin/env python3
"""Self-verifying ARM9 signature locator for AA1/JFA/T&T USA DS ROMs.

Reads arm9.bin from Phoenix-Wright-DS-USA/*.nds if present, otherwise directly
from the read-only *USA*.zip archives in the repository root. Asserts every
documented byte signature is at the recorded offset, and that the signatures marked
unique occur once, across AGYE (AA1), A2GE (JFA), and YG3E (T&T).
"""

from __future__ import annotations

import os
import struct
import sys
import zipfile
from dataclasses import dataclass
from typing import Dict, List, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE_RAM = 0x02000000

ROM_SOURCES = {
    "AGYE": (
        "Phoenix-Wright-DS-USA/Phoenix Wright - Ace Attorney (USA).nds",
        "Phoenix Wright - Ace Attorney (USA).zip",
    ),
    "A2GE": (
        "Phoenix-Wright-DS-USA/Phoenix Wright - Ace Attorney - Justice for All (USA).nds",
        "Phoenix Wright - Ace Attorney - Justice for All (USA).zip",
    ),
    "YG3E": (
        "Phoenix-Wright-DS-USA/Phoenix Wright - Ace Attorney - Trials and Tribulations (USA).nds",
        "Phoenix Wright - Ace Attorney - Trials and Tribulations (USA).zip",
    ),
}


@dataclass(frozen=True)
class SignatureCheck:
    name: str
    mode: str  # "ARM" or "DATA"
    ram_addr: int
    expected_hex: str
    unique: bool = True
    note: str = ""


CHECKS: Dict[str, List[SignatureCheck]] = {
    "AGYE": [
        SignatureCheck(
            "modparams_bss_end",
            "DATA",
            0x02000B14,
            "801a3202",
            unique=False,
            note="static_bss_end = 0x02321a80 (also referenced at 0x02005ce8)",
        ),
        SignatureCheck(
            "arena_lo_bss_end_lit",
            "DATA",
            0x02005CE8,
            "801a3202",
            unique=False,
            note="OS_InitArenaLo literal = 0x02321a80",
        ),
        SignatureCheck(
            "msg_line_width_fn",
            "ARM",
            0x02024874,
            "70402de9 0cc090e5 0030a0e3 1c419fe5",
            note="Line width calculation for English centering (reads fwt 0x020b3d08)",
        ),
        SignatureCheck(
            "msg_update_b_gate_1",
            "ARM",
            0x02024B20,
            "00009ae5 020b10e2 0a00000a",
            note="msg->flags & 0x800 (ALREADY_READ) gate before B-button check",
        ),
        SignatureCheck(
            "msg_update_b_gate_2",
            "ARM",
            0x02024B68,
            "020b11e2 0200000a 020a11e2 0890a011",
            note="msg->flags & 0x800 gate before forcing text speed delay = 0",
        ),
        SignatureCheck(
            "msg_update_en_speed_lookup",
            "ARM",
            0x02024BA0,
            "0400d4e5 010050e3 0900001a 100059e3",
            note="if (g_main->lang == 1 && speed < 16) speed = g_en_text_speed_table[speed]",
        ),
        SignatureCheck(
            "msg_default_speed_init",
            "ARM",
            0x02024F08,
            "b820c4e1 5020c4e5 5100c4e5 5200c4e5 5320c4e5",
            note="Initializes msg->text_speed (+0x51) and delay (+0x52) at message start",
        ),
        SignatureCheck(
            "msg_set_already_read_flag",
            "ARM",
            0x02025040,
            "b6f9ffeb 000050e3 00009415 020b8013 00008415 00009405 020bc003 00008405",
            note="Sets/clears MSG_FLAG_ALREADY_READ (0x800) from IsMessageRead (0x02023720)",
        ),
        SignatureCheck(
            "is_message_read",
            "ARM",
            0x02023720,
            "40209fe5 020051e1 0000a003 1eff2f01 803051e2",
            note="IsMessageRead(g_main, msg_id) — all 4 callers set/clear msg->flags & 0x800",
        ),
        SignatureCheck(
            "get_unlocked_episode_count",
            "ARM",
            0x02025CCC,
            "0c009fe5 6a00d0e5 4002a0e1 ff0000e2 1eff2fe1",
            note="Returns cleared episode count (patch to mov r0, #5; bx lr)",
        ),
        SignatureCheck(
            "mdt_op_0b_text_speed",
            "ARM",
            0x0202AC48,
            "0c1090e5 021081e2 0c1080e5 0c1090e5 b010d1e1 5110c0e5 5110d0e5 ff0051e3 0310a003 5110c005",
            note=".mdt opcode 0x0B handler (sets msg->text_speed, 0xFF -> 3)",
        ),
        SignatureCheck(
            "en_text_speed_table",
            "DATA",
            0x020B3C48,
            "00000000 01000000 01000000 02000000 02000000 03000000 03000000 04000000",
            unique=False,
            note="16-entry u32 frame delay table for English text",
        ),
        SignatureCheck(
            "mdt_opcode_jump_table",
            "DATA",
            0x020B3F98,
            "e0b30202 b4b30202 68b00202",
            note="Opcode jump table (0x00, 0x01, 0x02, ...)",
        ),
        SignatureCheck(
            "register_obj_sprite",
            "ARM",
            0x02042FE8,
            "00402de9 04d04de2",
            unique=False,
            note="RegisterObjSprite(slot, name, tiles, size)",
        ),
        SignatureCheck(
            "title_conti_load",
            "ARM",
            0x0204A374,
            "0400d5e5 94149fe5 94249fe5 94349fe5 17e3ffeb",
            note="Title screen loads conti0/conti1/conti2 sprites",
        ),
        SignatureCheck(
            "talk_sw_sel_load_loop",
            "ARM",
            0x0205558C,
            "0000d6e5 ff0050e3 1a00000a 9c1e9fe5 0410d1e5 010051e3",
            note="Talk menu loop loading sw_sel1..sw_sel4 topic buttons",
        ),
    ],
    "A2GE": [
        SignatureCheck(
            "modparams_bss_end",
            "DATA",
            0x02000B6C,
            "80013002",
            unique=False,
            note="static_bss_end = 0x02300180 (also referenced at 0x020058f4)",
        ),
        SignatureCheck(
            "arena_lo_bss_end_lit",
            "DATA",
            0x020058F4,
            "80013002",
            unique=False,
            note="OS_InitArenaLo literal = 0x02300180",
        ),
        SignatureCheck(
            "msg_update_b_gate_1",
            "ARM",
            0x02025510,
            "00009ae5 020b10e2 0a00000a",
            note="msg->flags & 0x800 (ALREADY_READ) gate before B-button check",
        ),
        SignatureCheck(
            "msg_update_b_gate_2",
            "ARM",
            0x02025558,
            "020b11e2 0200000a 020a11e2 0890a011",
            note="msg->flags & 0x800 gate before forcing text speed delay = 0",
        ),
        SignatureCheck(
            "msg_update_en_speed_lookup",
            "ARM",
            0x02025590,
            "0400d4e5 010050e3 0800001a 100059e3",
            note="if (g_main->lang == 1 && speed < 16) speed = g_en_text_speed_table[speed]",
        ),
        SignatureCheck(
            "msg_default_speed_init",
            "ARM",
            0x020258CC,
            "b820c4e1 5020c4e5 5100c4e5 5200c4e5 5320c4e5",
            note="Initializes msg->text_speed (+0x51) and delay (+0x52) at message start",
        ),
        SignatureCheck(
            "is_message_read",
            "ARM",
            0x02024280,
            "40209fe5 020051e1 0000a003 1eff2f01 803051e2",
            note="IsMessageRead(g_main, msg_id) — all 4 callers set/clear msg->flags & 0x800",
        ),
        SignatureCheck(
            "get_unlocked_episode_count",
            "ARM",
            0x02026728,
            "0c009fe5 8600d0e5 4002a0e1 ff0000e2 1eff2fe1",
            note="Returns cleared episode count (patch to mov r0, #4; bx lr)",
        ),
        SignatureCheck(
            "mdt_op_0b_text_speed",
            "ARM",
            0x0202B950,
            "0c1090e5 021081e2 0c1080e5 0c1090e5 b010d1e1 5110c0e5 5110d0e5 ff0051e3 0310a003 5110c005",
            note=".mdt opcode 0x0B handler (sets msg->text_speed, 0xFF -> 3)",
        ),
        SignatureCheck(
            "en_text_speed_table",
            "DATA",
            0x02094C44,
            "00000000 01000000 01000000 02000000 02000000 03000000 03000000 04000000",
            unique=False,
            note="16-entry u32 frame delay table for English text",
        ),
        SignatureCheck(
            "mdt_opcode_jump_table",
            "DATA",
            0x02094F94,
            "30c10202 04c10202 40bd0202",
            note="Opcode jump table (0x00, 0x01, 0x02, ...)",
        ),
        SignatureCheck(
            "register_obj_sprite",
            "ARM",
            0x0203EFE0,
            "00402de9 04d04de2",
            unique=False,
            note="RegisterObjSprite(slot, name, tiles, size)",
        ),
        SignatureCheck(
            "title_conti_load",
            "ARM",
            0x020467D4,
            "0400d5e5 ac149fe5 ac249fe5 ac349fe5 fde1ffeb",
            note="Title screen loads conti0/conti1/conti2 sprites",
        ),
        SignatureCheck(
            "talk_sw_sel_load_loop",
            "ARM",
            0x02053850,
            "ff0050e3 1a00000a e81e9fe5 0410d1e5 010051e3",
            note="Talk menu loop loading sw_sel1..sw_sel4 topic buttons",
        ),
    ],
    "YG3E": [
        SignatureCheck(
            "modparams_bss_end",
            "DATA",
            0x02000B6C,
            "60a33002",
            unique=False,
            note="static_bss_end = 0x0230a360 (also referenced at 0x02005910)",
        ),
        SignatureCheck(
            "arena_lo_bss_end_lit",
            "DATA",
            0x02005910,
            "60a33002",
            unique=False,
            note="OS_InitArenaLo literal = 0x0230a360",
        ),
        SignatureCheck(
            "msg_update_b_gate_1",
            "ARM",
            0x02023610,
            "00009ae5 020b10e3 0800000a",
            note="msg->flags & 0x800 (ALREADY_READ) gate before B-button check",
        ),
        SignatureCheck(
            "msg_update_b_gate_2",
            "ARM",
            0x02023650,
            "020b10e3 0200000a 020a10e3 0090a013",
            note="msg->flags & 0x800 gate before forcing text speed delay = 0",
        ),
        SignatureCheck(
            "msg_update_en_speed_lookup",
            "ARM",
            0x02023688,
            "0400d5e5 000050e3 0600000a 100059e3",
            note="if (g_main->lang != 0 && speed < 16) speed = g_en_text_speed_table[speed]",
        ),
        SignatureCheck(
            "msg_default_speed_init",
            "ARM",
            0x02023498,
            "b820c4e1 5020c4e5 5100c4e5 5200c4e5 5320c4e5",
            note="Initializes msg->text_speed (+0x51) and delay (+0x52) at message start",
        ),
        SignatureCheck(
            "is_message_read",
            "ARM",
            0x02025180,
            "40209fe5 020051e1 0000a003 1eff2f01 803051e2",
            note="IsMessageRead(g_main, msg_id) — all 4 callers set/clear msg->flags & 0x800",
        ),
        SignatureCheck(
            "get_unlocked_episode_count",
            "ARM",
            0x02028DDC,
            "0c009fe5 8600d0e5 4002a0e1 ff0000e2 1eff2fe1",
            note="Returns cleared episode count (patch to mov r0, #5; bx lr)",
        ),
        SignatureCheck(
            "mdt_op_0b_text_speed",
            "ARM",
            0x0202ADE0,
            "0c1090e5 021081e2 0c1080e5 b020d1e1 ff1002e2 ff0051e3 5120c0e5 0310a003 5110c005",
            note=".mdt opcode 0x0B handler (sets msg->text_speed, 0xFF -> 3)",
        ),
        SignatureCheck(
            "en_text_speed_table",
            "DATA",
            0x020AC050,
            "00000000 01000000 01000000 02000000 02000000 03000000 03000000 04000000",
            unique=False,
            note="16-entry u32 frame delay table for English text",
        ),
        SignatureCheck(
            "mdt_opcode_jump_table",
            "DATA",
            0x020ABE50,
            "eca50202 00a60202 40a60202",
            note="Opcode jump table (0x00, 0x01, 0x02, ...)",
        ),
        SignatureCheck(
            "register_obj_sprite",
            "ARM",
            0x0203C560,
            "08402de9 000050e3",
            unique=False,
            note="RegisterObjSprite(slot, name, tiles, size)",
        ),
        SignatureCheck(
            "title_conti_load",
            "ARM",
            0x020415D4,
            "0400d5e5 8c026ce1 0c2093e7 80349fe5 80149fe5 0c3093e7 dbebffeb",
            note="Title screen loads conti0/conti1 sprites",
        ),
        SignatureCheck(
            "talk_sw_sel_load_loop",
            "ARM",
            0x02050564,
            "00b0dae5 ff005be3 06108500 0000a003 1200c105 1300000a",
            note="Talk menu loop loading sw_sel1..sw_sel4 topic buttons",
        ),
    ],
}


def load_arm9(code: str) -> Tuple[bytes, int, int]:
    nds_rel, zip_rel = ROM_SOURCES[code]
    nds_path = os.path.join(ROOT, nds_rel)
    if os.path.exists(nds_path):
        with open(nds_path, "rb") as f:
            rom = f.read()
    else:
        zip_path = os.path.join(ROOT, zip_rel)
        with zipfile.ZipFile(zip_path) as zf:
            nds_name = next(n for n in zf.namelist() if n.lower().endswith(".nds"))
            rom = zf.read(nds_name)
    actual_code = rom[0x0C:0x10].decode("ascii", "replace")
    if actual_code != code:
        raise ValueError(f"Expected game code {code}, got {actual_code}")
    arm9_off, _entry, arm9_ram, arm9_size = struct.unpack_from("<4I", rom, 0x20)
    assert arm9_ram == BASE_RAM, f"{code}: unexpected arm9 RAM addr {arm9_ram:#x}"
    return rom[arm9_off : arm9_off + arm9_size], arm9_ram, arm9_size


def find_all(haystack: bytes, needle: bytes) -> List[int]:
    out: List[int] = []
    start = 0
    while True:
        idx = haystack.find(needle, start)
        if idx == -1:
            break
        out.append(idx)
        start = idx + 1
    return out


def verify_all() -> int:
    failures = 0
    total = 0
    for code, checks in CHECKS.items():
        arm9, ram_base, size = load_arm9(code)
        print(f"=== {code} (arm9 size=0x{size:x}, RAM=0x{ram_base:08x}..0x{ram_base+size:08x}) ===")
        for chk in checks:
            total += 1
            sig = bytes.fromhex(chk.expected_hex.replace(" ", ""))
            file_off = chk.ram_addr - ram_base
            actual = arm9[file_off : file_off + len(sig)]
            if actual != sig:
                print(f"  [FAIL] {chk.name} ({chk.mode}) @ 0x{chk.ram_addr:08x} (+0x{file_off:06x}): byte mismatch")
                print(f"         expected: {sig.hex()}")
                print(f"         actual:   {actual.hex()}")
                failures += 1
                continue
            hits = find_all(arm9, sig)
            if chk.unique and len(hits) != 1:
                print(
                    f"  [FAIL] {chk.name} ({chk.mode}) @ 0x{chk.ram_addr:08x}: "
                    f"expected unique match, found {len(hits)}: {[hex(ram_base+h) for h in hits[:6]]}"
                )
                failures += 1
                continue
            uniq_tag = "unique" if len(hits) == 1 else f"{len(hits)} hits"
            print(f"  [ OK ] {chk.name:28s} {chk.mode:4s} 0x{chk.ram_addr:08x} (+0x{file_off:06x}) [{uniq_tag}]")
    print(f"\nVerified {total - failures}/{total} checks across AGYE, A2GE, YG3E.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(verify_all())
