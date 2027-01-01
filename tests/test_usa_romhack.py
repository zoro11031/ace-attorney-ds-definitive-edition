"""Independent verification suite for patched US Ace Attorney DS HD-script ROMs and patches."""

from __future__ import annotations

import hashlib
import json
import os
import struct
import sys
import unittest
import zlib
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT_DIR / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import arm9_patch
import charmap
import gfx_data
import label_revisions
import lz10
import make_patches
import make_patches_usa
import mdt
import nds
import qol_backlog
import qol_hotspot
import transplant
import wrap

OUTPUT_DIR = ROOT_DIR / "output" / "usa"
PATCH_DIR = OUTPUT_DIR / "patches"
MAPPING_PATH = TOOLS_DIR / "mapping_usa.json"

ARM9_BASE = arm9_patch.ARM9_BASE
ARM_NOP_WORD = 0xE1A00000
BANNER_V1_SIZE = 0x840
MAX_PATCH_BYTES = 5 * 1024 * 1024

GAME_SPECS: dict[str, dict[str, Any]] = {
    "GS1": {
        "game_key": "AA1",
        "rom_code": "AGYE",
        "output_name": "Phoenix Wright - Ace Attorney (USA) (Definitive Edition).nds",
        "unlocked_ep_fn": 0x02025CCC,
    },
    "GS2": {
        "game_key": "JFA",
        "rom_code": "A2GE",
        "output_name": "Phoenix Wright - Ace Attorney - Justice for All (USA) (Definitive Edition).nds",
        "unlocked_ep_fn": 0x02026728,
    },
    "GS3": {
        "game_key": "T&T",
        "rom_code": "YG3E",
        "output_name": "Phoenix Wright - Ace Attorney - Trials and Tribulations (USA) (Definitive Edition).nds",
        "unlocked_ep_fn": 0x02028DDC,
    },
}


def _is_power_of_two(n: int) -> bool:
    return n > 0 and (n & (n - 1)) == 0


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _decode_arm_bl_target(src_addr: int, insn: int) -> int:
    """Decode the target address of an unconditional ARM BL instruction."""
    imm24 = insn & 0x00FFFFFF
    if imm24 & 0x00800000:
        imm24 -= 0x01000000
    return src_addr + 8 + (imm24 << 2)


def _visible_text(tokens: list[mdt.Token], game_key: str) -> str:
    return transplant._visible_text_ds(tokens, game_key)


class _LoadedUSGame:
    """Cached ROM bytes, ARM9 binary, and parsed mes_all.bin entries for one US game."""

    def __init__(self, mapping_key: str, cfg: dict[str, Any]) -> None:
        self.mapping_key = mapping_key
        self.spec = GAME_SPECS[mapping_key]
        self.game_key: str = self.spec["game_key"]
        self.rom_code: str = self.spec["rom_code"]
        self.arm9_spec = arm9_patch.SPECS[self.rom_code]
        self.cfg = cfg

        self.src_path = ROOT_DIR / cfg["rom_path"]
        self.dst_path = OUTPUT_DIR / self.spec["output_name"]
        self.src_bytes = self.src_path.read_bytes()
        self.dst_bytes = self.dst_path.read_bytes()
        self.src_hdr = nds.read_header(self.src_bytes)
        self.dst_hdr = nds.read_header(self.dst_bytes)
        self.src_arm9 = nds.read_arm9(self.src_bytes)
        self.dst_arm9 = nds.read_arm9(self.dst_bytes)

        self.widths = charmap.extract_font_widths(self.src_arm9, self.game_key, region="USA")
        self.src_mes = nds.unpack_mes_all(nds.read_file(self.src_bytes, "mes_all.bin"))
        self.dst_mes = nds.unpack_mes_all(nds.read_file(self.dst_bytes, "mes_all.bin"))
        self.scenarios_by_file: dict[str, dict[str, Any]] = {
            sc["hd_file"]: sc for sc in cfg["scenarios"]
        }

    def scenario_tokens(
        self, hd_file: str, *, patched: bool = True, slot_pos: int = 0
    ) -> list[list[mdt.Token]]:
        sc = self.scenarios_by_file[hd_file]
        eid = sc["en_entry_indices"][slot_pos]
        raw = lz10.decompress(self.dst_mes[eid] if patched else self.src_mes[eid])
        if sc["alignment"]["type"] == "stale_parent_offset_tail":
            _, _, _, segs = transplant._parse_stale_tail_ds(raw, sc["ds_n_msg"], sc["hd_n_msg"], self.mapping_key)
            return [s.tokens for s in segs]
        dm = mdt.parse(raw, self.mapping_key)
        return [dm.get_tokens(i) for i in range(dm.n_msg)]


_LOADED_GAMES: dict[str, _LoadedUSGame] = {}


def setUpModule() -> None:
    mapping = json.loads(MAPPING_PATH.read_text(encoding="utf-8"))
    for mk in ("GS1", "GS2", "GS3"):
        _LOADED_GAMES[mk] = _LoadedUSGame(mk, mapping["games"][mk])


class TestUSRomAndNitroFSIntegrity(unittest.TestCase):
    """Verify DS headers, cartridge sizes, region layout, FAT bounds, and untouched archives."""

    def test_header_crc16_and_game_code(self) -> None:
        for mk, g in _LOADED_GAMES.items():
            with self.subTest(game=mk, code=g.rom_code):
                self.assertEqual(g.dst_hdr.game_code, g.rom_code)
                calc_crc = nds.crc16_modbus(g.dst_bytes[:0x15E])
                self.assertEqual(
                    calc_crc,
                    g.dst_hdr.header_crc16,
                    f"{mk} header CRC16 mismatch: computed 0x{calc_crc:04X}, header 0x{g.dst_hdr.header_crc16:04X}",
                )
                # The 12 bytes after ARM9 start with the nitrocode. The header's ARM9 size excludes them.
                footers = [rom[h.arm9_rom_offset + h.arm9_size :][:12]
                           for rom, h in ((g.src_bytes, g.src_hdr), (g.dst_bytes, g.dst_hdr))]
                self.assertEqual(footers[0][:4], arm9_patch.NITROCODE)
                self.assertEqual(footers[1], footers[0])

    def test_rom_size_power_of_two_and_capacity(self) -> None:
        for mk, g in _LOADED_GAMES.items():
            with self.subTest(game=mk, code=g.rom_code):
                self.assertTrue(_is_power_of_two(len(g.dst_bytes)))
                self.assertEqual(len(g.dst_bytes), len(g.src_bytes))
                self.assertLessEqual(g.dst_hdr.rom_size_used, len(g.dst_bytes))

    def test_sections_and_fat_valid_in_bounds_and_non_overlapping(self) -> None:
        for mk, g in _LOADED_GAMES.items():
            with self.subTest(game=mk, code=g.rom_code):
                h = g.dst_hdr
                rom_len = len(g.dst_bytes)
                (banner_off,) = struct.unpack_from("<I", g.dst_bytes, 0x68)

                regions: list[tuple[int, int, str]] = [
                    (0, h.header_size, "header"),
                    (h.arm9_rom_offset, h.arm9_rom_offset + h.arm9_size, "arm9"),
                    (h.arm7_rom_offset, h.arm7_rom_offset + h.arm7_size, "arm7"),
                    (h.fnt_offset, h.fnt_offset + h.fnt_size, "fnt"),
                    (h.fat_offset, h.fat_offset + h.fat_size, "fat"),
                ]
                if banner_off != 0:
                    (banner_ver,) = struct.unpack_from("<H", g.dst_bytes, banner_off)
                    banner_size = BANNER_V1_SIZE if banner_ver == 1 else 0xA40
                    regions.append((banner_off, banner_off + banner_size, "banner"))

                fat = nds._read_fat(g.dst_bytes, h)
                self.assertGreater(len(fat), 0)
                for fid, (start, end) in enumerate(fat):
                    self.assertLessEqual(start, end, f"{mk} FAT[{fid}] inverted: {start} > {end}")
                    self.assertLessEqual(end, rom_len, f"{mk} FAT[{fid}] OOB: {end}")
                    if start < end:
                        regions.append((start, end, f"fat[{fid}]"))

                for start, end, name in regions:
                    self.assertGreaterEqual(start, 0, f"{mk} {name} start < 0")
                    self.assertLessEqual(start, end, f"{mk} {name} inverted: 0x{start:X} > 0x{end:X}")
                    self.assertLessEqual(end, rom_len, f"{mk} {name} OOB: 0x{end:X} > 0x{rom_len:X}")

                regions.sort()
                for i in range(len(regions) - 1):
                    _, cur_end, cur_name = regions[i]
                    next_start, _, next_name = regions[i + 1]
                    self.assertLessEqual(
                        cur_end,
                        next_start,
                        f"{mk} overlap: {cur_name} ends at 0x{cur_end:X} > {next_name} starts at 0x{next_start:X}",
                    )

    def test_only_revised_labels_differ_in_game_data(self) -> None:
        for mk, g in _LOADED_GAMES.items():
            with self.subTest(game=mk, code=g.rom_code):
                read = lambda rom, name: nds.read_file(rom, name)
                self.assertEqual(read(g.dst_bytes, "sound_data.sdat"), read(g.src_bytes, "sound_data.sdat"))

                orig, new = bytearray(read(g.src_bytes, "data.bin")), bytearray(read(g.dst_bytes, "data.bin"))
                self.assertEqual(len(new), len(orig))
                spec, revisions = gfx_data.GFX_SPECS[g.rom_code], label_revisions.REVISIONS[g.rom_code]
                changed = lambda pairs: {i for i, (a, b) in enumerate(pairs) if a != b}

                for key in ("cho", "nolb", "note"):
                    offset = getattr(spec, f"{key}_en").offset
                    before, span = gfx_data.unpack_sub_archive(orig, offset)
                    after, _ = gfx_data.unpack_sub_archive(new, offset)
                    self.assertEqual(len(after), len(before))
                    expected = revisions.get("facts" if key == "note" else key, {})
                    images = [(lz10.decompress(a), lz10.decompress(b)) for a, b in zip(before, after) if a or b]
                    self.assertTrue(all(len(a) == len(b) for a, b in images))
                    self.assertEqual(changed(images), set(expected), key)
                    if key == "cho":
                        before_cho, after_cho = before, after
                    elif key == "nolb":
                        after_nolb = after
                    new[offset : offset + span] = orig[offset : offset + span]

                # Buttons and names must show text: a blank or damaged image also differs from the original.
                letters = lambda text: len(text.replace(" ", ""))
                detail = lambda grid: sum(len(row) - max(map(row.count, set(row))) for row in grid)
                for index, text in revisions.get("cho", {}).items():
                    old, image = (
                        gfx_data.decode_button_bundle(lz10.decompress(entries[index]), 256, 32)[1]
                        for entries in (before_cho, after_cho)
                    )
                    self.assertEqual(image[:6] + image[-6:], old[:6] + old[-6:], f"cho {index} frame")
                    self.assertGreater(detail(image), 10 * letters(text), f"cho {index} has no text")
                for index, text in revisions.get("nolb", {}).items():
                    raw = lz10.decompress(after_nolb[index])
                    ink = sum((b & 15 == 2) + (b >> 4 == 2) for b in raw)
                    self.assertGreater(ink, 8 * letters(text), f"nolb {index} has no text")
                for key in ("sel", "ba"):
                    table = getattr(spec, f"{key}_en")
                    for index, text in revisions.get(key, {}).items():
                        at = table.offset + index * table.stride
                        old, image = (
                            gfx_data.decode_button_bundle(bytes(d[at : at + table.stride]), table.width, table.height)[1]
                            for d in (orig, new)
                        )
                        self.assertNotEqual(image, old, f"{key} {index}")
                        self.assertEqual(image[:6] + image[-6:], old[:6] + old[-6:], f"{key} {index} frame")
                        self.assertGreater(detail(image), 10 * letters(text), f"{key} {index} has no text")
                        new[at : at + table.stride] = orig[at : at + table.stride]
                widths = charmap.extract_font_widths(g.src_arm9, g.game_key, region="USA")
                for index, lines in revisions.get("desc", {}).items():
                    at = gfx_data.DESCRIPTIONS[g.rom_code][0] + index * gfx_data._DESC_STRIDE + 0x14
                    # The renderer reproduces original images (see the next test), so it gives the expected pixels.
                    grid = gfx_data.render_description(lines, bytes(orig), g.rom_code, widths)
                    pixels = gfx_data.encode_linear_4bpp(grid)
                    self.assertEqual(new[at : at + len(pixels)], pixels, f"desc {index}")
                    new[at : at + len(pixels)] = orig[at : at + len(pixels)]
                self.assertEqual(new, orig, "data outside the revised labels differs")

    def test_description_renderer_reproduces_original_images(self) -> None:
        samples = {
            "AGYE": (7, ["A statue in the shape", 'of "The Thinker."', "It's rather heavy."]),
            "A2GE": (9, ["Found under the victim's body.", "Pieces of near-sighted lenses", "were found nearby."]),
            "YG3E": (0, ["My superior and the head", "of Grossberg Law Offices."]),
        }
        for mk, g in _LOADED_GAMES.items():
            index, lines = samples[g.rom_code]
            data = nds.read_file(g.src_bytes, "data.bin")
            widths = charmap.extract_font_widths(nds.read_arm9(g.src_bytes), GAME_SPECS[mk]["game_key"], region="USA")
            at = gfx_data.DESCRIPTIONS[g.rom_code][0] + index * gfx_data._DESC_STRIDE + 0x14
            with self.subTest(game=mk):
                grid = gfx_data.render_description(lines, data, g.rom_code, widths)
                self.assertEqual(gfx_data.encode_linear_4bpp(grid), data[at : at + 0x2000])


class TestUSArm9QoLPatches(unittest.TestCase):
    """Verify ARM9 QoL binary patches, autoload ITCM entry, BSS bump, and hooks."""

    def test_b_skip_and_episode_count_hooks(self) -> None:
        """The hooks must point into ITCM. test_runtime_options checks what they do."""
        for mk, g in _LOADED_GAMES.items():
            word = lambda addr: struct.unpack_from("<I", g.dst_arm9, addr - ARM9_BASE)[0]
            with self.subTest(game=mk, code=g.rom_code):
                s = g.arm9_spec
                for addr in (*s.message_read_calls, s.ff_gate1_addr - 0x14):
                    self.assertEqual(word(addr) >> 24, 0xEB, f"no BL at 0x{addr:08X}")
                    disp = ((word(addr) & 0xFFFFFF) ^ 0x800000) - 0x800000
                    self.assertEqual((addr + 8 + disp * 4) >> 16, 0x01FF)
                for op in (0x02, 0x0A, 0x2D):
                    self.assertEqual(word(s.opcode_table_addr + op * 4) >> 16, 0x01FF)
                self.assertEqual(word(g.spec["unlocked_ep_fn"]), 0xE51FF004)  # ldr pc, [pc, #-4]
                self.assertEqual(word(g.spec["unlocked_ep_fn"] + 4) >> 16, 0x01FF)

    def test_itcm_autoload_bss_bump_and_hooks(self) -> None:
        for mk, g in _LOADED_GAMES.items():
            s = g.arm9_spec
            with self.subTest(game=mk, code=g.rom_code):
                # arm9_size matches extended arm9 binary.
                self.assertEqual(g.dst_hdr.arm9_size, len(g.dst_arm9))
                self.assertGreater(len(g.dst_arm9), len(g.src_arm9))

                # 3rd autoload entry (ITCM) present and consistent with arm9 layout.
                al_start, al_end = struct.unpack_from("<2I", g.dst_arm9, s.modparams_addr - ARM9_BASE)
                self.assertEqual(
                    al_end - al_start,
                    36,
                    f"{g.rom_code} autoload list size {al_end - al_start} != 36 (3 entries)",
                )
                self.assertEqual(al_end - ARM9_BASE, len(g.dst_arm9))

                payload_size = al_start - s.autoload_list_addr
                self.assertGreater(payload_size, 0)
                self.assertLessEqual(payload_size, s.itcm_cave_max_size)
                self.assertEqual(payload_size % 4, 0)

                entry3_dest, entry3_size, entry3_bss = struct.unpack_from(
                    "<3I", g.dst_arm9, (al_start + 24) - ARM9_BASE
                )
                self.assertEqual(entry3_dest, s.itcm_cave_base)
                self.assertEqual(entry3_size, payload_size)
                self.assertEqual(entry3_bss, 0)

                # static_bss_end bumped by BSS_BUMP in both modparams+0x10 and OS_InitArenaLo literal.
                expected_bss_end = s.static_bss_end + arm9_patch.BSS_BUMP
                (mp_bss_end,) = struct.unpack_from("<I", g.dst_arm9, (s.modparams_addr + 0x10) - ARM9_BASE)
                (lit_bss_end,) = struct.unpack_from("<I", g.dst_arm9, s.arena_bss_end_lit - ARM9_BASE)
                self.assertEqual(mp_bss_end, expected_bss_end)
                self.assertEqual(lit_bss_end, expected_bss_end)

                itcm_lo = s.itcm_cave_base
                itcm_hi = s.itcm_cave_base + payload_size

                # Text speed hook branches cleanly into ITCM; remaining hook slot instructions are NOPs.
                hook_off = s.text_speed_hook_addr - ARM9_BASE
                (bl_insn,) = struct.unpack_from("<I", g.dst_arm9, hook_off)
                self.assertEqual(
                    bl_insn & 0xFF000000,
                    0xEB000000,
                    f"{g.rom_code} text_speed_hook is not an unconditional BL: 0x{bl_insn:08X}",
                )
                bl_target = _decode_arm_bl_target(s.text_speed_hook_addr, bl_insn)
                self.assertGreaterEqual(bl_target, itcm_lo)
                self.assertLess(bl_target, itcm_hi)
                for i in range(1, s.text_speed_hook_instrs):
                    (nop_insn,) = struct.unpack_from("<I", g.dst_arm9, hook_off + i * 4)
                    self.assertEqual(nop_insn, ARM_NOP_WORD)

                # The title input state and the VBlank hook point into ITCM.
                (title_ptr,) = struct.unpack_from("<I", g.dst_arm9, s.title_input_slot_addr - ARM9_BASE)
                (vblank_bl,) = struct.unpack_from("<I", g.dst_arm9, s.vblank_hook_addr - ARM9_BASE)
                self.assertEqual(vblank_bl >> 24, 0xEB)
                backlog_call = qol_backlog.GAMES[g.rom_code]["call"]
                (backlog_bl,) = struct.unpack_from("<I", g.dst_arm9, backlog_call - ARM9_BASE)
                self.assertEqual(backlog_bl >> 24, 0xEB)
                examine = {
                    struct.unpack_from("<I", g.dst_arm9, slot - ARM9_BASE)[0]
                    for slot in qol_hotspot.GAMES[g.rom_code][1]
                }
                self.assertEqual(len(examine), 1, "every copy of the Examine handler must be replaced")
                for target in (
                    title_ptr,
                    _decode_arm_bl_target(s.vblank_hook_addr, vblank_bl),
                    _decode_arm_bl_target(backlog_call, backlog_bl),
                    *examine,
                ):
                    self.assertGreaterEqual(target, itcm_lo)
                    self.assertLess(target, itcm_hi)


class TestUSMesAllAndMDTIntegrity(unittest.TestCase):
    """Verify JP slot 0 preservation, EN slot 1 decompression, opcodes, jumps, and bounds."""

    def test_slot_counts_and_jp_slot0_identical(self) -> None:
        for mk, g in _LOADED_GAMES.items():
            with self.subTest(game=mk, code=g.rom_code):
                self.assertEqual(len(g.dst_mes), len(g.src_mes))
                self.assertEqual(len(g.dst_mes), g.cfg["mes_all_total_entries"])
                en_set = {eid for sc in g.cfg["scenarios"] for eid in sc["en_entry_indices"]}
                jp_slot0_ids = [eid for eid in range(len(g.src_mes)) if eid % 2 == 0]
                self.assertGreater(len(jp_slot0_ids), 0)

                for eid in range(len(g.src_mes)):
                    if eid not in en_set:
                        self.assertEqual(
                            g.dst_mes[eid],
                            g.src_mes[eid],
                            f"{mk} untouched mes_all[{eid}] changed",
                        )

                # Changed entries keep long runs of the original compressed bytes, so
                # patches stay small. The BIOS needs displacements of at least 2.
                changed = [(a, b) for a, b in zip(g.src_mes, g.dst_mes) if a != b]
                kept = 0
                for before, after in changed:
                    blocks = {before[i : i + 32] for i in range(len(before) - 31)}
                    kept += sum(after[i : i + 32] in blocks for i in range(len(after) - 31))
                    self.assertGreater(min(d for n, d in lz10._decode_tokens(after) if n > 1), 1)
                self.assertGreater(kept / sum(len(after) for _, after in changed), 0.35)

                if mk == "GS1":
                    # AGYE JP slot 0 uses raw 0x33-prefixed non-LZ10 entries.
                    raw_33 = [eid for eid in jp_slot0_ids if g.dst_mes[eid][:1] == b"\x33"]
                    self.assertGreater(len(raw_33), 0, "AGYE slot 0 missing expected raw 0x33 entries")
                else:
                    # A2GE / YG3E JP slot 0 entries are LZ10-compressed.
                    for eid in jp_slot0_ids:
                        self.assertEqual(g.dst_mes[eid][0], 0x10, f"{mk} slot 0 [{eid}] not LZ10")
                        raw = lz10.decompress(g.dst_mes[eid])
                        self.assertGreater(len(raw), 0)

    def test_en_slot1_clean_parse_no_unknown_opcodes_or_remainders(self) -> None:
        for mk, g in _LOADED_GAMES.items():
            with self.subTest(game=mk, code=g.rom_code):
                for sc in g.cfg["scenarios"]:
                    hf = sc["hd_file"]
                    is_stale = sc["alignment"]["type"] == "stale_parent_offset_tail"
                    for eid in sc["en_entry_indices"]:
                        self.assertEqual(g.dst_mes[eid][0], 0x10, f"{mk} {hf} slot {eid} not LZ10")
                        sr = lz10.decompress(g.src_mes[eid])
                        dr = lz10.decompress(g.dst_mes[eid])
                        src_n_msg = struct.unpack_from("<I", sr, 0)[0]
                        dst_n_msg = struct.unpack_from("<I", dr, 0)[0]
                        self.assertEqual(dst_n_msg, src_n_msg, f"{mk} {hf} n_msg changed")
                        self.assertEqual(dst_n_msg, sc["ds_n_msg"], f"{mk} {hf} n_msg != mapping")

                        hdr_end = 4 + dst_n_msg * 4
                        if is_stale:
                            _, s_tail, _, s_segs = transplant._parse_stale_tail_ds(
                                sr, sc["ds_n_msg"], sc["hd_n_msg"], mk
                            )
                            d_valid, d_tail, _, d_segs = transplant._parse_stale_tail_ds(
                                dr, sc["ds_n_msg"], sc["hd_n_msg"], mk
                            )
                            self.assertEqual(d_tail, s_tail, f"{mk} {hf} stale tail changed")
                            self.assertEqual(len(d_valid), sc["hd_n_msg"])
                            for off in d_valid:
                                self.assertGreaterEqual(off, hdr_end)
                                self.assertLessEqual(off, len(dr))
                            for i, (s_seg, d_seg) in enumerate(zip(s_segs, d_segs)):
                                for t in d_seg.tokens:
                                    if isinstance(t, mdt.ControlToken):
                                        self.assertIn(t.opcode, mdt.OPCODE_ARG_COUNTS)
                                if d_seg.tokens != s_seg.tokens:
                                    self.assertEqual(
                                        d_seg.raw_remainder,
                                        b"",
                                        f"{mk} {hf}[{i}] modified segment has raw remainder",
                                    )
                        else:
                            sm = mdt.parse(sr, mk)
                            dm = mdt.parse(dr, mk)
                            self.assertEqual(dm.n_msg, sm.n_msg)
                            for i, off in enumerate(dm.offsets):
                                if hdr_end <= sm.offsets[i] <= len(sr):
                                    self.assertGreaterEqual(off, hdr_end, f"{mk} {hf}[{i}] offset < hdr_end")
                                    self.assertLessEqual(off, len(dr), f"{mk} {hf}[{i}] offset > len")
                            for i in range(dm.n_msg):
                                s_seg = sm.get_segment_by_msg_index(i)
                                d_seg = dm.get_segment_by_msg_index(i)
                                if d_seg is None:
                                    continue
                                for t in d_seg.tokens:
                                    if isinstance(t, mdt.ControlToken):
                                        self.assertIn(t.opcode, mdt.OPCODE_ARG_COUNTS)
                                if s_seg is not None and d_seg.tokens != s_seg.tokens:
                                    self.assertEqual(
                                        d_seg.raw_remainder,
                                        b"",
                                        f"{mk} {hf}[{i}] modified segment has raw remainder",
                                    )

    def test_stale_parent_offset_tail_count_gs3(self) -> None:
        g = _LOADED_GAMES["GS3"]
        stale = [
            sc for sc in g.cfg["scenarios"] if sc["alignment"]["type"] == "stale_parent_offset_tail"
        ]
        self.assertEqual(len(stale), 10)

    def test_commands_and_jump_targets_unchanged(self) -> None:
        """Changed text keeps the commands, jump targets, and layout limits. Boxes with the same text do not change."""
        for mk, g in _LOADED_GAMES.items():
            with self.subTest(game=mk, code=g.rom_code):
                errors = []
                for sc in g.cfg["scenarios"]:
                    for eid in sc["en_entry_indices"]:
                        old, new = (lz10.decompress(mes[eid]) for mes in (g.src_mes, g.dst_mes))
                        errors += transplant.script_errors(old, new, sc, mk, g.widths)
                self.assertEqual(errors, [])

        # The place of commands that the port once moved or lost. Arguments are left out.
        for mk, hd_file, msg, expected in (
            ("GS3", "sc4_3_0b_text_u.mdt", 0, "There's[03] no way[03] you could have crossed the bridge,"
                                              "[4e] [1e][06][27][12]body or no body![2d]"),
            ("GS1", "sc4_3c_text_u.mdt", 1, "And the[12] testimony of[12] one Ms.[12] Angel[27] Starr[12] is[12] "
                                            "completely[12] incontestable![12][02]"),
            ("GS3", "sc4_2_0b_text_u.mdt", 80, "[12]I...[0c][12] I...[0c][0b] [12][06][27][12]...![12][0c][2d]"),
            ("GS1", "sc0_text_u.mdt", 101, '[03]"Why was the clock three hours slow?"[03][0b][02]'),
            ("GS3", "sc0_0_text_u.mdt", 4, "I can hardly breathe.[02][0e][12][06][27]No one's asking"),
        ):
            with self.subTest(game=mk, file=hd_file, message=msg):
                g = _LOADED_GAMES[mk]
                text = "".join(
                    charmap.decode_ds_codes([t.code], g.game_key) if isinstance(t, mdt.TextToken)
                    else " " if t.opcode == 0x01 else f"[{t.opcode:02x}]"
                    for t in g.scenario_tokens(hd_file)[msg]
                )
                self.assertIn(expected, text)

        # The characters "$", "[", "#", and the music note keep the glyphs of the original.
        for mk, hd_file, msg, glyph in (
            ("GS1", "sc3_5_text_u.mdt", 113, 0x184), ("GS1", "sc1_1_text_u.mdt", 91, 0x182),
            ("GS1", "sc2_1_text_u.mdt", 51, 0x185), ("GS3", "sc4_2_1b_text_u.mdt", 174, 0x17E),
        ):
            with self.subTest(game=mk, file=hd_file, message=msg, glyph=hex(glyph)):
                old, new = (
                    _LOADED_GAMES[mk].scenario_tokens(hd_file, patched=patched)[msg].count(mdt.TextToken(glyph))
                    for patched in (False, True))
                self.assertGreater(old, 0)
                self.assertEqual(new, old)

    def test_script_errors_finds_faults(self) -> None:
        """The check of the build reports each kind of fault, also in a script with a copied header end."""
        op = lambda code, *args: mdt.ControlToken(code, args)
        text = lambda s: [mdt.TextToken(c) for c in charmap.encode_unicode_to_ds(s, "AA1")]
        flash, shake, close, slow = op(0x12, 769, 8, 31), op(0x27, 30, 1), op(0x03, 0), op(0x0B, 5)

        def message(words: str, target: int) -> list[mdt.Token]:
            return [op(0x35, 0, target), op(0x03, 1), *text(words), close, flash, slow, shake, op(0x02),
                    *text("End"), op(0x36, 2), op(0x0D)]

        def script(tokens: list[mdt.Token], *label: int) -> bytes:
            # Message 0 is empty. The label is header entry 2 and goes to message 1.
            start = 12 + 4 * len(label)
            entries = [start, start + 2, *(1 << 16 | offset for offset in label)]
            return mdt.encode(mdt.MDTFile(
                entries, [mdt.MessageSegment(start, [op(0x0D)]), mdt.MessageSegment(start + 2, tokens)]))

        def offset(tokens: list[mdt.Token], token: mdt.Token) -> int:
            return transplant._offsets(tokens)[tokens.index(token)]

        words = ("Old", "Longer")
        old, good = (message(w, offset(message(w, 0), flash)) for w in words)
        old_raw = script(old, offset(old, shake))
        label = offset(good, shake)

        def without(token: mdt.Token) -> list[mdt.Token]:
            # The jump stays correct, so that only the missing command is reported.
            tokens = [t for t in good if t != token]
            return [op(0x35, 0, offset(tokens, flash)), *tokens[1:]]

        swapped = list(good)
        i, j = good.index(flash), good.index(shake)
        swapped[i], swapped[j] = shake, flash
        wrong_jump = [op(0x35, 0, offset(good, shake)), *good[1:]]
        cases = [
            (script(good, label), None),
            (script(swapped, label), "different commands or order"),
            (script(without(close), label - 4), "different color"),
            (script(without(slow), label - 4), "different text speed"),
            (script(wrong_jump, label), "jump target"),
            (script(good, label + 2), "label 2"),
        ]
        # These opcodes take a different number of arguments in the second game.
        self.assertEqual([mdt.arg_counts("GS2")[op] for op in (0x6C, 0x7D, 0x7E)], [0, 1, 1])
        for words, expected in (("x" * 33, "33 characters"), (" Old", "text did not")):
            tokens = message(words, offset(message(words, 0), flash))
            cases.append((script(tokens, offset(tokens, shake)), expected))
        for alignment in ("1:1", "stale_parent_offset_tail"):
            scenario = {"hd_file": "x", "ds_n_msg": 3, "hd_n_msg": 2, "alignment": {"type": alignment}}
            for raw, expected in cases:
                with self.subTest(alignment=alignment, expected=expected):
                    errors = transplant.script_errors(old_raw, raw, scenario, "GS1", _LOADED_GAMES["GS1"].widths)
                    self.assertTrue(any(expected in e for e in errors) if expected else not errors, errors)

        # The port moves a label that the script uses in the copied header end.
        hd = [t for t in message("Longer", 0) if not isinstance(t, mdt.TextToken)]
        hd[2:2] = [mdt.TextToken(ord(c) + 0x80) for c in "Longer"]
        hd[-2:-2] = [mdt.TextToken(ord(c) + 0x80) for c in "End"]
        scenario |= {"scenario_index": 0, "alignment": {"type": "stale_parent_offset_tail", "rules": [
            {"ds_range": [0, 1], "hd_range": [0, 1]}]}}
        result = transplant.transplant_scenario(
            old_raw, script(hd), scenario, "GS1", _LOADED_GAMES["GS1"].widths)
        self.assertEqual(result.ported, 1)
        self.assertEqual(struct.unpack_from("<I", result.patched_bytes, 12)[0], 1 << 16 | label)
        self.assertEqual(transplant.script_errors(old_raw, result.patched_bytes, scenario), [])

    def test_line_width_and_box_height_across_all_scenarios(self) -> None:
        for mk, g in _LOADED_GAMES.items():
            with self.subTest(game=mk, code=g.rom_code):
                mod_line_overflows: list[str] = []
                box_overflows: list[str] = []
                for sc in g.cfg["scenarios"]:
                    hf = sc["hd_file"]
                    s_all = g.scenario_tokens(hf, patched=False, slot_pos=0)
                    d_all = g.scenario_tokens(hf, patched=True, slot_pos=0)
                    for i, (st, dt) in enumerate(zip(s_all, d_all)):
                        vr = wrap.validate_tokens(
                            dt,
                            g.widths,
                            max_width=charmap.SAFE_MAX_LINE_WIDTH_PX,
                            max_lines=3,
                            label=f"{hf}[{i}]",
                        )
                        if vr.box_overflows:
                            box_overflows.extend(vr.overflow_samples or [f"{hf}[{i}]"])
                        if vr.line_overflows and dt != st:
                            mod_line_overflows.extend(vr.overflow_samples or [f"{hf}[{i}]"])

                self.assertEqual(
                    mod_line_overflows,
                    [],
                    f"{mk} modified lines > 238px: {mod_line_overflows[:10]}",
                )
                self.assertEqual(
                    box_overflows,
                    [],
                    f"{mk} boxes > 3 lines: {box_overflows[:10]}",
                )


class TestUSTranslationSpotChecks(unittest.TestCase):
    """Verify real HD Trilogy script revisions are present in all three US ROMs."""

    def test_aa1_us_hd_revisions(self) -> None:
        g = _LOADED_GAMES["GS1"]
        src_sc0 = g.scenario_tokens("sc0_text_u.mdt", patched=False)
        dst_sc0 = g.scenario_tokens("sc0_text_u.mdt", patched=True)

        msg0_dst = _visible_text(dst_sc0[0], "AA1")
        self.assertIn("I-I've", msg0_dst)
        self.assertNotIn("I--I've", msg0_dst)

        msg7_src = _visible_text(src_sc0[7], "AA1")
        msg7_dst = _visible_text(dst_sc0[7], "AA1")
        self.assertIn("Mr. Wright.", msg7_dst)
        self.assertNotIn("Mr. Wright.", msg7_src)

        msg25_dst = _visible_text(dst_sc0[25], "AA1")
        self.assertIn("-- Witness's Account --", msg25_dst)
        self.assertNotIn("----", msg25_dst)

    def test_jfa_us_hd_revision(self) -> None:
        g = _LOADED_GAMES["GS2"]
        src_txt = _visible_text(g.scenario_tokens("sc0_0_text_u.mdt", patched=False)[37], "JFA")
        dst_txt = _visible_text(g.scenario_tokens("sc0_0_text_u.mdt", patched=True)[37], "JFA")
        self.assertIn("gotten over 2 months ago", src_txt)
        self.assertIn("bought over 2 months ago", dst_txt)
        self.assertNotIn("gotten over 2 months ago", dst_txt)

    def test_tnt_us_hd_revisions(self) -> None:
        g = _LOADED_GAMES["GS3"]
        src_sc0 = g.scenario_tokens("sc0_0_text_u.mdt", patched=False)
        dst_sc0 = g.scenario_tokens("sc0_0_text_u.mdt", patched=True)

        msg1_src = _visible_text(src_sc0[1], "T&T")
        msg1_dst = _visible_text(dst_sc0[1], "T&T")
        self.assertIn("Five Years Earlier", msg1_dst)
        self.assertNotIn("Five Years Earlier", msg1_src)

        msg63_src = _visible_text(src_sc0[63], "T&T")
        msg63_dst = _visible_text(dst_sc0[63], "T&T")
        self.assertIn("laying there", msg63_src)
        self.assertIn("lying there", msg63_dst)
        self.assertNotIn("laying there", msg63_dst)


class TestUSDistributablePatches(unittest.TestCase):
    """Verify all 6 US .xdelta and .bps patches exist, stay compact, and round-trip identically."""

    def test_all_us_patches_exist_and_are_compact(self) -> None:
        readme_path = PATCH_DIR / "README.txt"
        self.assertTrue(readme_path.is_file(), f"Missing {readme_path}")

        readme = readme_path.read_text(encoding="utf-8")
        for label, code, src_name, dst_name in make_patches_usa.ROMS_USA:
            stem = os.path.splitext(dst_name)[0]
            src = (make_patches_usa.SRC_DIR / src_name).read_bytes()
            dst = (OUTPUT_DIR / dst_name).read_bytes()
            block = readme.split(f"\n{label} ({code})\n")[1].split("\n\n")[0]
            expected = [
                f"Base ROM:     {src_name}",
                f"Base CRC32:   {zlib.crc32(src):08X}",
                f"Base MD5:     {hashlib.md5(src).hexdigest().upper()}",
                f"Base SHA-256: {_sha256(src).upper()}",
                f"{stem}.xdelta ({(PATCH_DIR / f'{stem}.xdelta').stat().st_size:,} bytes)",
                f"{stem}.bps ({(PATCH_DIR / f'{stem}.bps').stat().st_size:,} bytes)",
                f"Out CRC32:    {zlib.crc32(dst):08X}",
                f"Out SHA-256:  {_sha256(dst).upper()}",
            ]
            for line in expected:
                with self.subTest(game=label, line=line):
                    self.assertIn(line, block)
            for ext in (".xdelta", ".bps"):
                p = PATCH_DIR / f"{stem}{ext}"
                with self.subTest(game=label, code=code, ext=ext):
                    self.assertTrue(p.is_file(), f"Missing patch {p}")
                    sz = p.stat().st_size
                    self.assertGreater(sz, 0, f"Empty patch {p}")
                    self.assertLess(
                        sz,
                        MAX_PATCH_BYTES,
                        f"Patch {p} too large: {sz:,} bytes (limit {MAX_PATCH_BYTES:,})",
                    )

    def test_us_xdelta_roundtrip_and_window_limit(self) -> None:
        for label, code, src_name, dst_name in make_patches_usa.ROMS_USA:
            stem = os.path.splitext(dst_name)[0]
            src = (make_patches_usa.SRC_DIR / src_name).read_bytes()
            dst = (OUTPUT_DIR / dst_name).read_bytes()
            patch = (PATCH_DIR / f"{stem}.xdelta").read_bytes()

            with self.subTest(game=label, code=code):
                self.assertEqual(patch[:4], b"\xd6\xc3\xc4\x00")
                pos = 5
                while pos < len(patch):
                    win_ind = patch[pos]
                    pos += 1
                    seg_len = 0
                    if win_ind & make_patches.VCD_SOURCE:
                        seg_len, pos = make_patches._vcd_decode_varint(patch, pos)
                        _, pos = make_patches._vcd_decode_varint(patch, pos)
                    delta_len, pos = make_patches._vcd_decode_varint(patch, pos)
                    delta_end = pos + delta_len
                    tgt_win_len, _ = make_patches._vcd_decode_varint(patch, pos)
                    self.assertLessEqual(
                        seg_len + tgt_win_len,
                        8 * 1024 * 1024,
                        f"{label} ({code}) VCDIFF window exceeds 8 MB: seg={seg_len}, tgt={tgt_win_len}",
                    )
                    pos = delta_end
                rebuilt = make_patches.apply_xdelta(src, patch)
                self.assertEqual(_sha256(rebuilt), _sha256(dst))

    def test_us_bps_roundtrip_sha256(self) -> None:
        for label, code, src_name, dst_name in make_patches_usa.ROMS_USA:
            stem = os.path.splitext(dst_name)[0]
            src = (make_patches_usa.SRC_DIR / src_name).read_bytes()
            dst = (OUTPUT_DIR / dst_name).read_bytes()
            patch = (PATCH_DIR / f"{stem}.bps").read_bytes()

            with self.subTest(game=label, code=code):
                self.assertEqual(patch[:4], b"BPS1")
                rebuilt = make_patches.apply_bps(src, patch)
                self.assertEqual(_sha256(rebuilt), _sha256(dst))


if __name__ == "__main__":
    unittest.main()
