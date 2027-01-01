#!/usr/bin/env python3
"""Assemble and apply confirmed ARM9 QoL patches for US Ace Attorney DS ROMs."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import struct
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
ROOT_DIR = TOOLS_DIR.parent
ASM_DIR = ROOT_DIR / "asm"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import mdt
import nds

ARM9_BASE = 0x02000000
NITROCODE = struct.pack("<I", 0xDEC00621)
SCRIPT_ID_MARK = b"QSID"  # before the ID in asm/qol_save.c
ARM_NOP = b"\x00\x00\xa0\xe1"  # mov r0, r0
BSS_BUMP = 0xE000
PAGE_WAIT_OPCODES = (0x02, 0x0A, 0x2D)

# Core sources, then one optional module per feature: tools/qol_<name>.py with
#   SOURCES: list of file names in asm/
#   defines(code) -> {macro: int}           passed to every asm/ file
#   patches(code, syms) -> [(addr, original_bytes, new_bytes)]
CORE_SOURCES = ("qol_hooks.S", "qol_options.c")
FEATURE_MODULES = ("qol_hotspot", "qol_backlog", "qol_save")


@dataclass(frozen=True)
class GameSpec:
    code: str
    mapping_key: str
    rom_path: str
    modparams_addr: int
    autoload_list_addr: int
    static_bss_end: int
    arena_bss_end_lit: int
    itcm_cave_base: int
    itcm_cave_max_size: int
    ff_gate1_addr: int
    ff_gate1_orig: bytes
    ff_gate2_addr: int
    ff_gate2_orig: bytes
    opcode_table_addr: int  # script opcode handlers
    page_wait_addr: int  # handler of PAGE_WAIT_OPCODES
    message_read_addr: int
    message_read_calls: tuple[int, ...]  # each result sets or clears msg->flags & 0x800
    unlocked_ep_fn_addr: int
    unlocked_ep_count: int
    text_speed_hook_addr: int
    text_speed_hook_instrs: int
    en_speed_table_addr: int
    g_key_addr: int
    g_touch_addr: int
    play_se_addr: int
    g_main_addr: int
    logo_load_addr: int  # start of the boot state that loads and shows the Capcom logo
    logo_end_addr: int  # the last instructions of the state that hides it
    title_input_slot_addr: int
    orig_title_input_addr: int
    menu_index_off: int
    has_save_addr: int
    draw_quad_addr: int
    cursor_frame_addr: int
    arrow_art_offs: tuple[int, int]  # data.bin: epi_sel0 (right), epi_sel1 (left)
    back_tab_offs: tuple[int, int]  # data.bin: 16x32 OBJ tiles x5, palette
    unlocked_ep_off: int  # g_main byte; the high nibble is the count
    card_fns: tuple[int, int, int, int]  # lock, unlock, read, write
    shadow_oam_main_addr: int
    shadow_dispcnt_main_addr: int
    vblank_hook_addr: int
    dc_flush_range_addr: int


SPECS: dict[str, GameSpec] = {
    "AGYE": GameSpec(
        code="AGYE",
        mapping_key="GS1",
        rom_path="Phoenix-Wright-DS-USA/Phoenix Wright - Ace Attorney (USA).nds",
        modparams_addr=0x02000B04,
        autoload_list_addr=0x020CCEE0,
        static_bss_end=0x02321A80,
        arena_bss_end_lit=0x02005CE8,
        itcm_cave_base=0x01FF9600,
        itcm_cave_max_size=0x6900,
        ff_gate1_addr=0x02024B28,
        ff_gate1_orig=bytes.fromhex("0a00000a"),
        ff_gate2_addr=0x02024B6C,
        ff_gate2_orig=bytes.fromhex("0200000a"),
        opcode_table_addr=0x020B3F98,
        page_wait_addr=0x0202B068,
        message_read_addr=0x02023720,
        message_read_calls=(0x02025040, 0x020294F8, 0x02029640, 0x0205A808),
        unlocked_ep_fn_addr=0x02025CCC,
        unlocked_ep_count=5,
        text_speed_hook_addr=0x02024BAC,
        text_speed_hook_instrs=4,
        en_speed_table_addr=0x020B3C48,
        g_key_addr=0x020CDEDC,
        g_touch_addr=0x020CE3E4,
        play_se_addr=0x020258F4,
        g_main_addr=0x020CEB08,
        logo_load_addr=0x0201A784,
        logo_end_addr=0x0201A848,
        title_input_slot_addr=0x020BBC04,
        orig_title_input_addr=0x0204D16C,
        menu_index_off=0xE31,
        has_save_addr=0x020287E0,
        draw_quad_addr=0x02040ED0,
        cursor_frame_addr=0x02037124,
        arrow_art_offs=(0x254E5B0, 0x254E844),
        back_tab_offs=(0x2F5C408, 0x2F51288),
        unlocked_ep_off=0x6A,
        card_fns=(0x020688AC, 0x02068850, 0x02068788, 0x020686C0),
        shadow_oam_main_addr=0x020CFC54,
        shadow_dispcnt_main_addr=0x020CE2E0,
        vblank_hook_addr=0x02019E10,
        dc_flush_range_addr=0x02005B4C,
    ),
    "A2GE": GameSpec(
        code="A2GE",
        mapping_key="GS2",
        rom_path="Phoenix-Wright-DS-USA/Phoenix Wright - Ace Attorney - Justice for All (USA).nds",
        modparams_addr=0x02000B5C,
        autoload_list_addr=0x020A6A20,
        static_bss_end=0x02300180,
        arena_bss_end_lit=0x020058F4,
        itcm_cave_base=0x01FF8400,
        itcm_cave_max_size=0x7B00,
        ff_gate1_addr=0x02025518,
        ff_gate1_orig=bytes.fromhex("0a00000a"),
        ff_gate2_addr=0x0202555C,
        ff_gate2_orig=bytes.fromhex("0200000a"),
        opcode_table_addr=0x02094F94,
        page_wait_addr=0x0202BD40,
        message_read_addr=0x02024280,
        message_read_calls=(0x020259FC, 0x0202A018, 0x0202A154, 0x02058A24),
        unlocked_ep_fn_addr=0x02026728,
        unlocked_ep_count=4,
        text_speed_hook_addr=0x0202559C,
        text_speed_hook_instrs=4,
        en_speed_table_addr=0x02094C44,
        g_key_addr=0x020A9CC0,
        g_touch_addr=0x020AA3E8,
        play_se_addr=0x02026304,
        g_main_addr=0x020AB58C,
        logo_load_addr=0x0201A384,
        logo_end_addr=0x0201A43C,
        title_input_slot_addr=0x02099870,
        orig_title_input_addr=0x02049564,
        menu_index_off=0xE41,
        has_save_addr=0x02029324,
        draw_quad_addr=0x0203D108,
        cursor_frame_addr=0x020374A0,
        arrow_art_offs=(0x83E804, 0x83EA98),
        back_tab_offs=(0xEA9564, 0xE9CA64),
        unlocked_ep_off=0x86,
        card_fns=(0x02060AA0, 0x02060A48, 0x02060978, 0x020608A4),
        shadow_oam_main_addr=0x020ABD5C,
        shadow_dispcnt_main_addr=0x020AA0E4,
        vblank_hook_addr=0x02019A74,
        dc_flush_range_addr=0x02005760,
    ),
    "YG3E": GameSpec(
        code="YG3E",
        mapping_key="GS3",
        rom_path="Phoenix-Wright-DS-USA/Phoenix Wright - Ace Attorney - Trials and Tribulations (USA).nds",
        modparams_addr=0x02000B5C,
        autoload_list_addr=0x020B9240,
        static_bss_end=0x0230A360,
        arena_bss_end_lit=0x02005910,
        itcm_cave_base=0x01FF8400,
        itcm_cave_max_size=0x7B00,
        ff_gate1_addr=0x02023618,
        ff_gate1_orig=bytes.fromhex("0800000a"),
        ff_gate2_addr=0x02023654,
        ff_gate2_orig=bytes.fromhex("0200000a"),
        opcode_table_addr=0x020ABE50,
        page_wait_addr=0x0202A640,
        message_read_addr=0x02025180,
        message_read_calls=(0x020232A4, 0x02029A24, 0x02029AEC, 0x02056A5C),
        unlocked_ep_fn_addr=0x02028DDC,
        unlocked_ep_count=5,
        text_speed_hook_addr=0x02023694,
        text_speed_hook_instrs=3,
        en_speed_table_addr=0x020AC050,
        g_key_addr=0x020BC4D0,
        g_touch_addr=0x020BC888,
        play_se_addr=0x02025484,
        g_main_addr=0x020BD2EC,
        logo_load_addr=0x0201989C,
        logo_end_addr=0x02019948,
        title_input_slot_addr=0x020B1CA8,
        orig_title_input_addr=0x0203EC38,
        menu_index_off=0xE41,
        has_save_addr=0x02025D54,
        draw_quad_addr=0x0203B6C8,
        cursor_frame_addr=0x02039E70,
        arrow_art_offs=(0x79EA24, 0x79ECB8),
        back_tab_offs=(0x101E8A0, 0x1011DA0),
        unlocked_ep_off=0x86,
        card_fns=(0x020756DC, 0x0207572C, 0x0207577C, 0x0207584C),
        shadow_oam_main_addr=0x020BDAC4,
        shadow_dispcnt_main_addr=0x020BC884,
        vblank_hook_addr=0x02018EA8,
        dc_flush_range_addr=0x0200577C,
    ),
}

BY_MAPPING_KEY: dict[str, GameSpec] = {s.mapping_key: s for s in SPECS.values()}


def _encode_arm_bl(src_addr: int, dst_addr: int) -> bytes:
    """Encode an unconditional ARM `bl` instruction from src_addr to dst_addr."""
    diff = dst_addr - (src_addr + 8)
    if diff % 4 != 0:
        raise ValueError(f"Unaligned BL target: 0x{src_addr:08X} -> 0x{dst_addr:08X}")
    imm24 = diff >> 2
    if not (-0x800000 <= imm24 <= 0x7FFFFF):
        raise ValueError(f"BL target out of range: 0x{src_addr:08X} -> 0x{dst_addr:08X}")
    insn = 0xEB000000 | (imm24 & 0x00FFFFFF)
    return struct.pack("<I", insn)


def feature_modules() -> list:
    """Return the feature modules that exist in tools/."""
    return [
        importlib.import_module(name)
        for name in FEATURE_MODULES
        if importlib.util.find_spec(name) is not None
    ]


def _rom_art_header(spec: GameSpec) -> str:
    """Return C arrays with the menu arrows and Back tab, read from the user's ROM."""
    data = nds.read_file(ROOT_DIR / spec.rom_path, "data.bin")
    tiles = b""
    for off in spec.arrow_art_offs:  # 32x32 linear 4bpp after a 0x14-byte header
        if data[off : off + 4] != bytes.fromhex("03020200"):
            raise ValueError(f"{spec.code} arrow image mismatch at data.bin+0x{off:X}")
        px = data[off + 0x14 : off + 0x214]
        for ty in range(4):
            for tx in range(4):
                for y in range(8):
                    row = (ty * 8 + y) * 16 + tx * 4
                    tiles += px[row : row + 4]
    tab, tab_pal = spec.back_tab_offs
    tiles += data[tab : tab + 0x500]
    arrow_pal = data[spec.arrow_art_offs[0] + 0x214 :][:32]

    def array(name: str, raw: bytes) -> str:
        values = struct.unpack(f"<{len(raw) // 2}H", raw)
        return f"static const u16 {name}[] = {{{','.join(map(str, values))}}};\n"

    return (
        array("ART_TILES", tiles)
        + array("ART_ARROW_PALETTE", arrow_pal)
        + array("ART_BACK_PALETTE", data[tab_pal : tab_pal + 32])
    )


def compile_itcm_payload(spec: GameSpec) -> tuple[bytes, dict[str, int]]:
    """Compile the asm/ sources and link them at spec.itcm_cave_base."""
    defines = {
        "ORIG_TITLE_INPUT": spec.orig_title_input_addr,
        "MENU_INDEX_OFF": spec.menu_index_off,
        "HAS_SAVE_ADDR": spec.has_save_addr,
        "DRAW_QUAD_ADDR": spec.draw_quad_addr,
        "CURSOR_FRAME_ADDR": spec.cursor_frame_addr,
        "UNLOCKED_EP_OFF": spec.unlocked_ep_off,
        "EPISODE_COUNT": spec.unlocked_ep_count,
        "CARD_LOCK_ADDR": spec.card_fns[0],
        "CARD_UNLOCK_ADDR": spec.card_fns[1],
        "CARD_READ_ADDR": spec.card_fns[2],
        "CARD_WRITE_ADDR": spec.card_fns[3],
        "G_MAIN_ADDR": spec.g_main_addr,
        "G_KEY_ADDR": spec.g_key_addr,
        "G_TOUCH_ADDR": spec.g_touch_addr,
        "PLAY_SE_ADDR": spec.play_se_addr,
        "QOL_STATE_ADDR": spec.static_bss_end,
        "ORIG_PAGE_WAIT_ADDR": spec.page_wait_addr,
        "QOL_STATE_SIZE": BSS_BUMP,
        "EN_SPEED_TABLE_ADDR": spec.en_speed_table_addr,
        "SHADOW_OAM_MAIN_ADDR": spec.shadow_oam_main_addr,
        "SHADOW_DISPCNT_MAIN_ADDR": spec.shadow_dispcnt_main_addr,
        "DC_FLUSH_RANGE_ADDR": spec.dc_flush_range_addr,
    }
    sources = list(CORE_SOURCES)
    for mod in feature_modules():
        defines.update(mod.defines(spec.code))
        sources.extend(mod.SOURCES)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ld_script = tmp / "itcm.ld"
        elf_path = tmp / "qol.elf"
        bin_path = tmp / "qol.bin"
        ld_script.write_text(
            f"""
SECTIONS {{
  . = 0x{spec.itcm_cave_base:08x};
  .text : {{ *(.text.entry) *(.text*) *(.rodata*) }}
  .forbidden : {{ *(.data*) *(.bss*) *(COMMON) }}
  ASSERT(SIZEOF(.forbidden) == 0, "QoL code must keep state at QOL_STATE_ADDR")
  /DISCARD/ : {{ *(.ARM.exidx*) *(.ARM.extab*) *(.ARM.attributes) *(.comment) *(.note*) }}
}}
""",
            encoding="utf-8",
        )
        arg_counts = mdt.arg_counts(spec.mapping_key)
        counts = ",".join(str(arg_counts[op]) for op in range(128))
        opcode_table = f"static const u8 OPCODE_ARG_COUNTS[128] = {{{counts}}};\n"
        (tmp / "qol_generated.h").write_text(_rom_art_header(spec) + opcode_table, encoding="utf-8")
        flags = [f"-I{tmp}"] + [f"-D{name}=0x{value:08x}" for name, value in defines.items()]
        objs = []
        for name in sources:
            obj = tmp / f"{name}.o"
            subprocess.check_call(
                [
                    "clang", "--target=armv5te-none-eabi", "-marm", "-Os", "-ffreestanding",
                    "-fno-builtin", "-fno-stack-protector", "-Wall", "-Wextra", *flags,
                    "-c", str(ASM_DIR / name), "-o", str(obj),
                ]
            )
            objs.append(str(obj))
        subprocess.check_call(
            ["ld.lld", "-e", "qol_title_input", "-T", str(ld_script), *objs, "-o", str(elf_path)]
        )
        subprocess.check_call(["llvm-objcopy", "-O", "binary", str(elf_path), str(bin_path)])
        nm_out = subprocess.check_output(["llvm-nm", str(elf_path)], text=True)
        syms: dict[str, int] = {}
        for line in nm_out.splitlines():
            parts = line.split()
            if len(parts) == 3:
                syms[parts[2]] = int(parts[0], 16)

        payload = bin_path.read_bytes()

    # Pad payload to 4-byte boundary for NitroSDK CRT0 word copy loop.
    rem = len(payload) % 4
    if rem:
        payload += b"\x00" * (4 - rem)

    if len(payload) > spec.itcm_cave_max_size:
        raise ValueError(
            f"{spec.code} ITCM payload too large: {len(payload)} > {spec.itcm_cave_max_size}"
        )

    return payload, syms


def verify_original_signatures(arm9: bytes, spec: GameSpec) -> None:
    """Assert every patch target matches expected original bytes before modifying."""
    def _off(addr: int) -> int:
        return addr - ARM9_BASE

    g1 = arm9[_off(spec.ff_gate1_addr) : _off(spec.ff_gate1_addr) + 4]
    if g1 != spec.ff_gate1_orig:
        raise ValueError(f"{spec.code} ff_gate1 mismatch at 0x{spec.ff_gate1_addr:08X}: {g1.hex()}")

    g2 = arm9[_off(spec.ff_gate2_addr) : _off(spec.ff_gate2_addr) + 4]
    if g2 != spec.ff_gate2_orig:
        raise ValueError(f"{spec.code} ff_gate2 mismatch at 0x{spec.ff_gate2_addr:08X}: {g2.hex()}")

    (shift_insn,) = struct.unpack_from("<I", arm9, _off(spec.ff_gate1_addr - 0x14))
    if shift_insn != 0xE1A00240:  # asr r0, r0, #4
        raise ValueError(f"{spec.code} no-skip test mismatch: 0x{shift_insn:08X}")
    for addr in spec.message_read_calls:
        if arm9[_off(addr) : _off(addr) + 4] != _encode_arm_bl(addr, spec.message_read_addr):
            raise ValueError(f"{spec.code} IsMessageRead call mismatch at 0x{addr:08X}")

    for op in PAGE_WAIT_OPCODES:
        (handler,) = struct.unpack_from("<I", arm9, _off(spec.opcode_table_addr + op * 4))
        if handler != spec.page_wait_addr:
            raise ValueError(f"{spec.code} handler mismatch for opcode 0x{op:02X}: 0x{handler:08X}")

    # Verify text_speed_hook starts with `cmp r9, #16` (0xE3590010).
    (cmp_insn,) = struct.unpack_from("<I", arm9, _off(spec.text_speed_hook_addr))
    if cmp_insn != 0xE3590010:
        raise ValueError(
            f"{spec.code} text_speed_hook mismatch at 0x{spec.text_speed_hook_addr:08X}: 0x{cmp_insn:08X}"
        )

    # Verify modparams.static_bss_end and OS_InitArenaLo literal match.
    (mp_bss_end,) = struct.unpack_from("<I", arm9, _off(spec.modparams_addr + 0x10))
    (lit_bss_end,) = struct.unpack_from("<I", arm9, _off(spec.arena_bss_end_lit))
    if mp_bss_end != spec.static_bss_end or lit_bss_end != spec.static_bss_end:
        raise ValueError(
            f"{spec.code} static_bss_end mismatch: modparams=0x{mp_bss_end:08X}, "
            f"lit=0x{lit_bss_end:08X}, expected=0x{spec.static_bss_end:08X}"
        )

    # Verify autoload_list location and 2 existing entries.
    al_start, al_end = struct.unpack_from("<2I", arm9, _off(spec.modparams_addr))
    if al_start != spec.autoload_list_addr or (al_end - al_start) != 24:
        raise ValueError(
            f"{spec.code} autoload_list mismatch: 0x{al_start:08X}..0x{al_end:08X}"
        )

    # Verify the logo states: `bl`, and `ldr r0, [pc, ...]; mov r1, #0; strb r1, [r0]`.
    (load_insn,) = struct.unpack_from("<I", arm9, _off(spec.logo_load_addr))
    end_insns = struct.unpack_from("<3I", arm9, _off(spec.logo_end_addr))
    if load_insn >> 24 != 0xEB or end_insns[0] >> 12 != 0xE59F0 or end_insns[1:] != (0xE3A01000, 0xE5C01000):
        raise ValueError(f"{spec.code} boot logo mismatch at 0x{spec.logo_load_addr:08X}")

    # Verify title_menu_table[2] points to the original input handler.
    (t2,) = struct.unpack_from("<I", arm9, _off(spec.title_input_slot_addr))
    if t2 != spec.orig_title_input_addr:
        raise ValueError(
            f"{spec.code} title input slot mismatch: 0x{t2:08X} != 0x{spec.orig_title_input_addr:08X}"
        )

    # Verify the VBlank hook site is `bl DC_FlushRange`.
    expected_bl = _encode_arm_bl(spec.vblank_hook_addr, spec.dc_flush_range_addr)
    actual_bl = arm9[_off(spec.vblank_hook_addr) : _off(spec.vblank_hook_addr) + 4]
    if actual_bl != expected_bl:
        raise ValueError(
            f"{spec.code} vblank_hook mismatch at 0x{spec.vblank_hook_addr:08X}: "
            f"{actual_bl.hex()} != {expected_bl.hex()}"
        )


def patch_arm9(arm9: bytes, game_code_or_key: str) -> tuple[bytes, dict[str, object]]:
    """Apply all confirmed QoL patches to a US Ace Attorney ARM9 binary."""
    if game_code_or_key in SPECS:
        spec = SPECS[game_code_or_key]
    elif game_code_or_key in BY_MAPPING_KEY:
        spec = BY_MAPPING_KEY[game_code_or_key]
    else:
        raise KeyError(f"Unknown game identifier: {game_code_or_key!r}")

    verify_original_signatures(arm9, spec)
    payload, syms = compile_itcm_payload(spec)

    buf = bytearray(arm9)

    def _off(addr: int) -> int:
        return addr - ARM9_BASE

    # 1. Let B skip unread text while the option is on.
    for addr in spec.message_read_calls:
        buf[_off(addr) : _off(addr) + 4] = _encode_arm_bl(addr, syms["qol_message_read"])
    no_skip_addr = spec.ff_gate1_addr - 0x14
    buf[_off(no_skip_addr) : _off(no_skip_addr) + 4] = _encode_arm_bl(no_skip_addr, syms["qol_no_skip_stub"])

    # 1b. Let Autoplay end the wait at the end of a text box.
    for op in PAGE_WAIT_OPCODES:
        struct.pack_into("<I", buf, _off(spec.opcode_table_addr + op * 4), syms["qol_page_wait"])

    # 2. Redirect GetUnlockedEpisodeCount(): ldr pc, [pc, #-4]; .word target
    struct.pack_into(
        "<2I", buf, _off(spec.unlocked_ep_fn_addr), 0xE51FF004, syms["qol_unlocked_episodes"])

    # 3. Hook English text speed lookup into ITCM routine.
    bl_insn = _encode_arm_bl(spec.text_speed_hook_addr, syms["qol_text_speed_stub"])
    hook_off = _off(spec.text_speed_hook_addr)
    buf[hook_off : hook_off + 4] = bl_insn
    for i in range(1, spec.text_speed_hook_instrs):
        buf[hook_off + i * 4 : hook_off + (i + 1) * 4] = ARM_NOP

    # 4. Route the title menu's input state through the Options wrapper.
    struct.pack_into("<I", buf, _off(spec.title_input_slot_addr), syms["qol_title_input"])

    # 4a. Skip the logo: branch from the state that loads it to the end of the one that hides it.
    logo_off = _off(spec.logo_load_addr)
    branch = _encode_arm_bl(spec.logo_load_addr, spec.logo_end_addr)
    buf[logo_off : logo_off + 4] = branch[:3] + b"\xEA"

    # 4b. Hook `bl DC_FlushRange(shadow_oam_main, 1024)` right before GX_LoadOam.
    vblank_off = _off(spec.vblank_hook_addr)
    buf[vblank_off : vblank_off + 4] = _encode_arm_bl(spec.vblank_hook_addr, syms["qol_vblank_stub"])

    # 4c. Feature module patches.
    for mod in feature_modules():
        for addr, original, new in mod.patches(spec.code, syms):
            off = _off(addr)
            if bytes(buf[off : off + len(original)]) != original or len(original) != len(new):
                raise ValueError(f"{spec.code} {mod.__name__} mismatch at 0x{addr:08X}")
            buf[off : off + len(new)] = new

    # 5. Bump static_bss_end in both modparams+0x10 and OS_InitArenaLo literal.
    new_bss_end = spec.static_bss_end + BSS_BUMP
    struct.pack_into("<I", buf, _off(spec.modparams_addr + 0x10), new_bss_end)
    struct.pack_into("<I", buf, _off(spec.arena_bss_end_lit), new_bss_end)

    # 6. Append ITCM payload at old autoload_list address and write 3-entry autoload_list.
    al_off = _off(spec.autoload_list_addr)
    old_entries = bytes(buf[al_off : al_off + 24])
    new_entry = struct.pack("<3I", spec.itcm_cave_base, len(payload), 0)
    new_al_list_addr = spec.autoload_list_addr + len(payload)

    # Truncate at old autoload_list, append payload + updated 3-entry autoload_list.
    buf = buf[:al_off]
    buf.extend(payload)
    buf.extend(old_entries)
    buf.extend(new_entry)

    # Update modparams.autoload_start and modparams.autoload_end.
    struct.pack_into("<2I", buf, _off(spec.modparams_addr), new_al_list_addr, new_al_list_addr + 36)

    info = {
        "code": spec.code,
        "orig_arm9_size": len(arm9),
        "new_arm9_size": len(buf),
        "itcm_cave_base": f"0x{spec.itcm_cave_base:08X}",
        "itcm_payload_size": len(payload),
        "qol_state_addr": f"0x{spec.static_bss_end:08X}",
        "new_bss_end": f"0x{new_bss_end:08X}",
        "qol_text_speed_stub": f"0x{syms['qol_text_speed_stub']:08X}",
        "qol_title_input": f"0x{syms['qol_title_input']:08X}",
        "new_autoload_list": f"0x{new_al_list_addr:08X}",
    }
    return bytes(buf), info


def script_id(mes_all: bytes) -> int:
    """Return the ID of a set of scripts. Saves contain it (see asm/qol_save.c). It is never 0."""
    return int.from_bytes(hashlib.sha256(mes_all).digest()[:4], "little") or 1


def set_script_id(arm9: bytes, mes_all: bytes) -> bytes:
    """Write the ID of the built scripts to an ARM9 from patch_arm9()."""
    if arm9.count(SCRIPT_ID_MARK) != 1:
        raise ValueError("script ID position not found")
    off = arm9.index(SCRIPT_ID_MARK) + len(SCRIPT_ID_MARK)
    return arm9[:off] + struct.pack("<I", script_id(mes_all)) + arm9[off + 4 :]


def _arm9_footer(rom: bytes, hdr: nds.NDSHeader) -> bytes:
    """Return the 12 bytes after ARM9, or b"" if the ROM has none.

    The words are the nitrocode, the offset of the module parameters in ARM9, and 0.
    The header's ARM9 size does not include them.
    """
    end = hdr.arm9_rom_offset + hdr.arm9_size
    footer = rom[end : end + 12]
    return footer if footer[:4] == NITROCODE else b""


def _align_up(val: int, align: int) -> int:
    rem = val % align
    return val if rem == 0 else val + (align - rem)


def repack_rom_extended_arm9(
    src_nds: str | Path,
    dst_nds: str | Path,
    replacements: dict[str, bytes],
    arm9: bytes,
    *,
    align: int = 0x200,
) -> nds.NDSHeader:
    """Repack a DS ROM allowing ARM9 to grow past its original slot.

    Shifts ARM7, FNT, FAT, banner, and NitroFS file data by a single aligned offset
    when len(arm9) exceeds arm7_rom_offset - arm9_rom_offset.
    """
    src_data = bytes(Path(src_nds).read_bytes())
    if "mes_all.bin" in replacements and set_script_id(arm9, replacements["mes_all.bin"]) != arm9:
        raise ValueError("The ARM9 has the ID of other scripts. Call set_script_id() first.")
    hdr = nds.read_header(src_data)
    if hdr.arm9_overlay_size != 0 or hdr.arm7_overlay_size != 0:
        raise ValueError("Overlay relocation not supported by repack_rom_extended_arm9")

    fat = nds._read_fat(src_data, hdr)
    files = nds.list_files(src_data)

    id_replacements: dict[int, bytes] = {}
    for key, payload in replacements.items():
        if key in files:
            fid = files[key]
        elif isinstance(key, str) and key.isdigit() and 0 <= int(key) < len(fat):
            fid = int(key)
        else:
            raise FileNotFoundError(f"NitroFS file {key!r} not found in {src_nds}")
        id_replacements[fid] = bytes(payload)

    arm9_bytes = bytes(arm9)
    footer = _arm9_footer(src_data, hdr)  # patch_arm9() does not move the module parameters
    new_arm9_end = hdr.arm9_rom_offset + len(arm9_bytes) + len(footer)
    if new_arm9_end <= hdr.arm7_rom_offset:
        shift = 0
    else:
        shift = _align_up(new_arm9_end - hdr.arm7_rom_offset, align)

    new_arm7_off = hdr.arm7_rom_offset + shift
    new_fnt_off = hdr.fnt_offset + shift
    new_fat_off = hdr.fat_offset + shift
    (orig_banner_off,) = struct.unpack_from("<I", src_data, 0x68)
    new_banner_off = (orig_banner_off + shift) if orig_banner_off else 0

    first_file_orig = min(start for start, _ in fat) if fat else len(src_data)
    new_data_start = _align_up(first_file_orig + shift, align)

    out = bytearray()
    # Header + secure area + original ARM9 prefix up to arm9_rom_offset.
    out.extend(src_data[: hdr.arm9_rom_offset])
    out.extend(arm9_bytes)
    out.extend(footer)
    if len(out) < new_arm7_off:
        out.extend(b"\x00" * (new_arm7_off - len(out)))

    # Preserve exact bytes between arm7_rom_offset and first_file_orig (ARM7, FNT, FAT, banner).
    out.extend(src_data[hdr.arm7_rom_offset : first_file_orig])
    if len(out) < new_data_start:
        out.extend(b"\xFF" * (new_data_start - len(out)))

    # Rebuild NitroFS files in original FAT order.
    order = sorted(range(len(fat)), key=lambda i: (fat[i][0], i))
    new_fat: list[tuple[int, int]] = [(0, 0)] * len(fat)
    for fid in order:
        orig_start, orig_end = fat[fid]
        payload = id_replacements.get(fid, src_data[orig_start:orig_end])
        cur = _align_up(len(out), align)
        if cur > len(out):
            out.extend(b"\xFF" * (cur - len(out)))
        out.extend(payload)
        new_fat[fid] = (cur, cur + len(payload))

    rom_used = len(out)

    # Update FAT entries.
    for fid, (start, end) in enumerate(new_fat):
        struct.pack_into("<2I", out, new_fat_off + fid * 8, start, end)

    # Pad to original ROM size (or next power of 2 if larger).
    target_size = len(src_data)
    while target_size < rom_used:
        target_size *= 2
    if len(out) < target_size:
        out.extend(b"\xFF" * (target_size - len(out)))

    # Update header fields.
    struct.pack_into("<I", out, 0x2C, len(arm9_bytes))
    struct.pack_into("<I", out, 0x30, new_arm7_off)
    struct.pack_into("<I", out, 0x40, new_fnt_off)
    struct.pack_into("<I", out, 0x48, new_fat_off)
    if orig_banner_off:
        struct.pack_into("<I", out, 0x68, new_banner_off)
    struct.pack_into("<I", out, 0x80, rom_used)
    crc = nds.crc16_modbus(out[:0x15E])
    struct.pack_into("<H", out, 0x15E, crc)

    Path(dst_nds).write_bytes(out)
    return nds.read_header(out)


def _check() -> int:
    for code, spec in SPECS.items():
        rom_path = ROOT_DIR / spec.rom_path
        arm9 = nds.read_arm9(rom_path)
        patched, info = patch_arm9(arm9, code)

        # Verify patched ROM header CRC16 and NitroFS layout using a temp file.
        with tempfile.TemporaryDirectory() as td:
            tmp_rom = Path(td) / f"{code}_test.nds"
            hdr = repack_rom_extended_arm9(rom_path, tmp_rom, {}, patched)
            raw = tmp_rom.read_bytes()
            calc_crc = nds.crc16_modbus(raw[:0x15E])
            assert calc_crc == hdr.header_crc16, f"{code} header CRC mismatch"
            assert nds.read_arm9(raw) == patched, f"{code} ARM9 readback mismatch"
            expected_footer = NITROCODE + struct.pack("<2I", spec.modparams_addr - ARM9_BASE, 0)
            assert _arm9_footer(raw, hdr) == expected_footer, f"{code} ARM9 footer mismatch"
            orig_files = sorted(nds.list_files(rom_path).keys())
            new_files = sorted(nds.list_files(raw).keys())
            assert orig_files == new_files, f"{code} NitroFS file list mismatch"

        print(
            f"[OK] {code}: orig=0x{info['orig_arm9_size']:X} new=0x{info['new_arm9_size']:X} "
            f"itcm={info['itcm_cave_base']} (+{info['itcm_payload_size']} B) "
            f"state={info['qol_state_addr']} bss_end={info['new_bss_end']} "
            f"speed_stub={info['qol_text_speed_stub']} title_input={info['qol_title_input']} "
            f"crc=0x{hdr.header_crc16:04X}"
        )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="US Ace Attorney ARM9 QoL patcher")
    parser.add_argument("--check", action="store_true", help="Verify signatures, build ITCM caves, and test ROM repack")
    args = parser.parse_args()
    if args.check:
        return _check()
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
