#!/usr/bin/env python3
"""Build all three HD-script-ported USA Ace Attorney DS ROMs and diff reports."""

from __future__ import annotations

import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
ROOT_DIR = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import arm9_patch
import charmap
import crypto
import gfx_data
import label_revisions
import lz10
import mdt
import nds
import transplant
import wrap

# Size of the RAM buffer that holds the decompressed script. The next variable follows it.
SCRIPT_BUFFER_SIZES = {"GS1": 0x2D000, "GS2": 0x3E800, "GS3": 0x32000}

# New text of system messages. The original questions say that play is suspended, which is true
# only with Quality of Life off, and that the default settings are restored. Erasing keeps the settings.
SYSTEM_MESSAGES = {1: "Save your game?", 4: "Erase all save data?", 6: "Game saved."}

OUTPUT_ROM_NAMES_USA: dict[str, str] = {
    "GS1": "Phoenix Wright - Ace Attorney (USA) (Definitive Edition).nds",
    "GS2": "Phoenix Wright - Ace Attorney - Justice for All (USA) (Definitive Edition).nds",
    "GS3": "Phoenix Wright - Ace Attorney - Trials and Tribulations (USA) (Definitive Edition).nds",
}

PRESERVED_OPCODES: tuple[int, ...] = (0x0A, 0x34)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _extract_opcode_args(tokens: list[mdt.Token], opcode: int) -> list[tuple[int, ...]]:
    return [
        t.args
        for t in tokens
        if isinstance(t, mdt.ControlToken) and t.opcode == opcode
    ]


def _verify_output_rom(
    src_rom_path: Path,
    dst_rom_path: Path,
    game_cfg: dict[str, Any],
    game_key: str,
    widths: list[int],
    modified_map: dict[str, list[int]],
    untouched_hashes: dict[int, str],
    data_bin: bytes,
    patched_arm9: bytes,
) -> dict[str, Any]:
    """Read back the written ROM from disk and verify CRC16, slots, opcodes, and layout."""
    dst_bytes = dst_rom_path.read_bytes()
    hdr = nds.read_header(dst_bytes)
    calc_crc = nds.crc16_modbus(dst_bytes[:0x15E])
    crc_valid = calc_crc == hdr.header_crc16

    orig_data_bin = nds.read_file(src_rom_path, "data.bin")
    new_data_bin = nds.read_file(dst_bytes, "data.bin")
    data_bin_ok = new_data_bin == data_bin
    data_bin_unchanged = orig_data_bin == new_data_bin

    orig_sound = nds.read_file(src_rom_path, "sound_data.sdat")
    new_sound = nds.read_file(dst_bytes, "sound_data.sdat")
    sound_sdat_unchanged = orig_sound == new_sound

    arm9_ok = nds.read_arm9(dst_bytes) == patched_arm9

    orig_mes_entries = nds.unpack_mes_all(nds.read_file(src_rom_path, "mes_all.bin"))
    mes_entries = nds.unpack_mes_all(nds.read_file(dst_bytes, "mes_all.bin"))
    untouched_mismatches: list[int] = []
    for eid, expected_hash in untouched_hashes.items():
        if _sha256(mes_entries[eid]) != expected_hash:
            untouched_mismatches.append(eid)

    unknown_opcodes = 0
    unmapped_chars = 0
    line_overflows = 0
    box_overflows = 0
    max_line_width = 0
    opcode_arg_diffs: dict[str, int] = {f"0x{op:02X}": 0 for op in PRESERVED_OPCODES}
    overflow_samples: list[str] = []
    script_errors: list[str] = []

    ds_to_char = charmap.DS_TO_CHAR[game_key]
    for scenario in game_cfg["scenarios"]:
        hd_file = scenario["hd_file"]
        mod_indices = set(modified_map.get(hd_file, []))
        for eid in scenario["en_entry_indices"]:
            orig_raw = lz10.decompress(orig_mes_entries[eid])
            raw = lz10.decompress(mes_entries[eid])
            script_errors += transplant.script_errors(orig_raw, raw, scenario, game_key, widths)
            orig_messages = transplant.load_script(orig_raw, scenario, game_key)[1]
            messages = transplant.load_script(raw, scenario, game_key)[1]

            for toks in messages:
                for t in toks:
                    if isinstance(t, mdt.ControlToken) and t.opcode not in mdt.OPCODE_ARG_COUNTS:
                        unknown_opcodes += 1

            # Verify 0x0A and 0x34 opcode argument sequences match the original US ROM.
            for orig_toks, toks in zip(orig_messages, messages):
                for op in PRESERVED_OPCODES:
                    if _extract_opcode_args(toks, op) != _extract_opcode_args(orig_toks, op):
                        opcode_arg_diffs[f"0x{op:02X}"] += 1

            # Check strict width, box height, and unmapped chars on every modified message.
            for mi in mod_indices:
                toks = messages[mi]
                known = ds_to_char.keys() | {t.code for t in orig_messages[mi] if isinstance(t, mdt.TextToken)}
                for t in toks:
                    if isinstance(t, mdt.TextToken) and t.code not in known:
                        unmapped_chars += 1
                vr = wrap.validate_tokens(
                    toks,
                    widths,
                    max_width=charmap.SAFE_MAX_LINE_WIDTH_PX,
                    label=f"{hd_file}[{mi}]",
                    original=orig_messages[mi],
                )
                if vr.max_line_width_px > max_line_width:
                    max_line_width = vr.max_line_width_px
                line_overflows += vr.line_overflows
                box_overflows += vr.box_overflows
                if vr.overflow_samples and len(overflow_samples) < 10:
                    overflow_samples.extend(vr.overflow_samples[: 10 - len(overflow_samples)])

    return {
        "rom_code": hdr.game_code,
        "rom_size_bytes": len(dst_bytes),
        "rom_used_bytes": hdr.rom_size_used,
        "header_crc16": f"0x{hdr.header_crc16:04X}",
        "header_crc16_valid": crc_valid,
        "data_bin_ok": data_bin_ok,
        "data_bin_unchanged": data_bin_unchanged,
        "sound_sdat_unchanged": sound_sdat_unchanged,
        "arm9_ok": arm9_ok,
        "untouched_slots_checked": len(untouched_hashes),
        "untouched_slot_mismatches": untouched_mismatches,
        "unknown_opcodes": unknown_opcodes,
        "unmapped_chars": unmapped_chars,
        "opcode_arg_diffs": opcode_arg_diffs,
        "modified_max_line_width_px": max_line_width,
        "modified_line_overflows": line_overflows,
        "modified_box_overflows": box_overflows,
        "overflow_samples": overflow_samples,
        "script_errors": script_errors,
    }


def _write_game_diffs(
    diffs_dir: Path,
    game_key: str,
    summary: dict[str, Any],
    all_diffs: list[transplant.MessageDiff],
) -> None:
    diffs_dir.mkdir(parents=True, exist_ok=True)
    json_path = diffs_dir / f"{game_key}_diff.json"
    txt_path = diffs_dir / f"{game_key}_diff.txt"

    json_payload = {
        **summary,
        "sample_diffs": [
            {
                "hd_file": d.hd_file,
                "ds_msg_index": d.ds_msg_index,
                "hd_msg_index": d.hd_msg_index,
                "before": d.before_text,
                "after": d.after_text,
                "lines_wrapped": d.lines_wrapped,
                "page_breaks_inserted": d.page_breaks_inserted,
            }
            for d in all_diffs
            if d.status == "ported"
        ][:200],
        "skipped": [
            {
                "hd_file": d.hd_file,
                "ds_msg_index": d.ds_msg_index,
                "hd_msg_index": d.hd_msg_index,
                "status": d.status,
                "note": d.note,
            }
            for d in all_diffs
            if d.status.startswith("skipped_")
        ],
    }
    json_path.write_text(json.dumps(json_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    v = summary["verification"]
    lines = [
        f"=== {game_key} (USA / {v['rom_code']}) Diff Summary ===",
        f"ROM: {summary['output_rom']}",
        f"Size: {v['rom_size_bytes']} bytes (used: {v['rom_used_bytes']})",
        f"Header CRC16: {v['header_crc16']} (valid={v['header_crc16_valid']})",
        f"Aligned messages: {summary['total_aligned']}",
        f"Ported (modified): {summary['ported']}",
        f"Unchanged: {summary['unchanged']}",
        f"Skipped (unmapped JP/chars): {summary['skipped_unmapped']}",
        f"Skipped (only on DS): {summary['skipped_stub']}",
        f"Header entries that are jump labels: {summary['jump_labels']}",
        f"Skipped (GS1 sys_mes shift): {summary['skipped_sys_mes_shift']}",
        f"Skipped (structural mismatch): {summary['skipped_structural']}",
        f"Lines wrapped: {summary['lines_wrapped']}",
        f"Page breaks inserted: {summary['page_breaks_inserted']}",
        f"data.bin ok: {v['data_bin_ok']} (unchanged={v['data_bin_unchanged']})",
        f"sound_data.sdat unchanged: {v['sound_sdat_unchanged']}",
        f"0x0A/0x34 arg diffs: {v['opcode_arg_diffs']}",
        f"Untouched slots checked: {v['untouched_slots_checked']} (mismatches={v['untouched_slot_mismatches']})",
        "",
        "--- Sample Ported Messages ---",
    ]
    shown = 0
    for d in all_diffs:
        if d.status != "ported":
            continue
        lines.append(f"[{d.hd_file} msg {d.ds_msg_index}]")
        lines.append(f"  DS: {d.before_text}")
        lines.append(f"  HD: {d.after_text}")
        shown += 1
        if shown >= 15:
            break
    txt_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_game(
    mapping_key: str,
    game_cfg: dict[str, Any],
    output_dir: Path,
    diffs_dir: Path,
    *,
    data_bin: bytes,
    patched_arm9: bytes,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    game_key = wrap.normalize_game_key(mapping_key)
    src_rom = ROOT_DIR / game_cfg["rom_path"]
    hd_dir = ROOT_DIR / game_cfg["hd_scenario_dir"]
    dst_rom = output_dir / OUTPUT_ROM_NAMES_USA[mapping_key]

    widths = charmap.extract_font_widths(patched_arm9, game_key, region="USA")
    mes_entries = nds.unpack_mes_all(nds.read_file(src_rom, "mes_all.bin"))

    en_entry_set: set[int] = set()
    for sc in game_cfg["scenarios"]:
        en_entry_set.update(sc["en_entry_indices"])

    # Every slot 0 entry (and any untouched slot 1 entry) must remain byte-identical.
    untouched_hashes = {
        eid: _sha256(mes_entries[eid])
        for eid in range(len(mes_entries))
        if eid not in en_entry_set
    }

    totals = {
        "total_aligned": 0,
        "ported": 0,
        "unchanged": 0,
        "skipped_unmapped": 0,
        "skipped_stub": 0,
        "jump_labels": 0,
        "skipped_sys_mes_shift": 0,
        "skipped_structural": 0,
        "lines_wrapped": 0,
        "page_breaks_inserted": 0,
    }
    fallbacks_global: dict[str, str] = {}
    all_diffs: list[transplant.MessageDiff] = []
    modified_map: dict[str, list[int]] = {}

    for scenario in game_cfg["scenarios"]:
        hd_file = scenario["hd_file"]
        en_indices = scenario["en_entry_indices"]
        ds_raw = lz10.decompress(mes_entries[en_indices[0]])
        hd_raw = crypto.decrypt_file(hd_dir / hd_file)

        res = transplant.transplant_scenario(ds_raw, hd_raw, scenario, mapping_key, widths)
        modified_map[hd_file] = res.modified_ds_indices
        if hd_file == "sys_mes_u.mdt":
            res.patched_bytes = _replace_system_messages(res.patched_bytes or ds_raw, mapping_key)
            res.ported += len(SYSTEM_MESSAGES)
            modified_map[hd_file] = sorted({*res.modified_ds_indices, *SYSTEM_MESSAGES})

        if res.ported > 0:
            if len(res.patched_bytes) > SCRIPT_BUFFER_SIZES[mapping_key]:
                raise ValueError(f"{scenario['hd_file']}: {len(res.patched_bytes)} bytes exceed the script buffer")
            compressed = lz10.pad_to_4(lz10.recompress(mes_entries[en_indices[0]], res.patched_bytes))
            for eid in en_indices:
                mes_entries[eid] = compressed

        totals["total_aligned"] += res.total_aligned
        totals["ported"] += res.ported
        totals["unchanged"] += res.unchanged
        totals["skipped_unmapped"] += res.skipped_unmapped
        totals["skipped_stub"] += res.skipped_stub
        totals["jump_labels"] += res.jump_labels
        totals["skipped_sys_mes_shift"] += res.skipped_sys_mes_shift
        totals["skipped_structural"] += res.skipped_structural
        totals["lines_wrapped"] += res.lines_wrapped
        totals["page_breaks_inserted"] += res.page_breaks_inserted
        fallbacks_global.update(res.fallbacks_used)
        all_diffs.extend(res.diffs)

    new_mes_all = nds.pack_mes_all(mes_entries, align=4)
    replacements = {"mes_all.bin": new_mes_all, "data.bin": data_bin}
    patched_arm9 = arm9_patch.set_script_id(patched_arm9, new_mes_all)

    dst_rom.parent.mkdir(parents=True, exist_ok=True)
    arm9_patch.repack_rom_extended_arm9(src_rom, dst_rom, replacements, patched_arm9)

    verification = _verify_output_rom(
        src_rom,
        dst_rom,
        game_cfg,
        game_key,
        widths,
        modified_map,
        untouched_hashes,
        data_bin,
        patched_arm9,
    )

    try:
        rel_out = str(dst_rom.relative_to(ROOT_DIR))
    except ValueError:
        rel_out = str(dst_rom)

    summary: dict[str, Any] = {
        "mapping_key": mapping_key,
        "game": game_key,
        "region": "USA",
        "source_rom": game_cfg["rom_path"],
        "output_rom": rel_out,
        "scenarios": len(game_cfg["scenarios"]),
        **totals,
        "fallbacks_count": len(fallbacks_global),
        "verification": verification,
    }
    _write_game_diffs(diffs_dir, game_key, summary, all_diffs)

    samples: list[dict[str, str]] = []
    for d in all_diffs:
        if d.status == "ported" and 20 <= len(d.after_text) <= 140 and d.before_text != d.after_text:
            samples.append(
                {
                    "loc": f"{d.hd_file} msg {d.ds_msg_index}",
                    "before": d.before_text,
                    "after": d.after_text,
                }
            )
            if len(samples) >= 3:
                break

    return summary, samples


def _replace_system_messages(raw: bytes, mapping_key: str) -> bytes:
    """Replace the text of SYSTEM_MESSAGES with one line in the center of the panel.

    This does not update jumps, so the build stops if one goes to these messages.
    """
    script = mdt.parse(raw, mapping_key)
    starts = {seg.offset for seg in script.segments}
    for index in SYSTEM_MESSAGES:
        labels = [e for e in script.offsets if e not in starts and e >> 16 == index]
        jumps = [t for t in script.get_tokens(index) if isinstance(t, mdt.ControlToken) and t.opcode == transplant.JUMP_IF]
        if labels or jumps:
            raise ValueError(f"system message {index} has jumps or labels, which the new text would break")
    for index, text in SYSTEM_MESSAGES.items():
        seg = script.get_segment_by_msg_index(index)
        chars = [i for i, t in enumerate(seg.tokens) if isinstance(t, mdt.TextToken)]
        before = [t for t in seg.tokens[: chars[0]] if t.opcode not in (0x01, 0x03)]
        codes = charmap.encode_unicode_to_ds(text, wrap.normalize_game_key(mapping_key))
        line = [*transplant.ADDED_SYSTEM_COMMANDS.get(index, []), mdt.ControlToken(0x01), *map(mdt.TextToken, codes)]
        seg.tokens = before + line + seg.tokens[chars[-1] + 1 :]
    return mdt.encode(script)


def _build_and_report(mapping_key: str, game_cfg: dict[str, Any]) -> bool:
    """Build one game and print its report. Return whether every check passed."""
    output_dir = ROOT_DIR / "output" / "usa"
    diffs_dir = output_dir / "diffs"
    ok = True
    src_rom = ROOT_DIR / game_cfg["rom_path"]
    arm9 = nds.read_arm9(src_rom)
    patched_arm9, qol_info = arm9_patch.patch_arm9(arm9, mapping_key)
    code = qol_info["code"]
    widths = charmap.extract_font_widths(arm9, wrap.normalize_game_key(mapping_key), region="USA")
    labels = gfx_data.patch_data_bin(
        nds.read_file(src_rom, "data.bin"), code, label_revisions.REVISIONS[code], widths
    )
    summary, samples = build_game(
        mapping_key,
        game_cfg,
        output_dir,
        diffs_dir,
        data_bin=labels,
        patched_arm9=patched_arm9,
    )
    print(
        f"  QoL ARM9 ({qol_info['code']}): itcm={qol_info['itcm_cave_base']} "
        f"(+{qol_info['itcm_payload_size']} B), state={qol_info['qol_state_addr']}, "
        f"new_arm9=0x{qol_info['new_arm9_size']:X}"
    )
    v = summary["verification"]
    op_diff_total = sum(v["opcode_arg_diffs"].values())

    print(f"=== {summary['game']} ({mapping_key} / {v['rom_code']}) ===")
    print(f"  Output: {summary['output_rom']}")
    print(f"  Size: {v['rom_size_bytes']} bytes (used: {v['rom_used_bytes']})")
    print(f"  CRC16: {v['header_crc16']} (valid={v['header_crc16_valid']})")
    print(
        f"  Messages: aligned={summary['total_aligned']}, ported={summary['ported']}, "
        f"unchanged={summary['unchanged']}, "
        f"skipped_unmapped={summary['skipped_unmapped']}, "
        f"skipped_stub={summary['skipped_stub']}, "
        f"jump_labels={summary['jump_labels']}, "
        f"skipped_sys_mes={summary['skipped_sys_mes_shift']}, "
        f"skipped_structural={summary['skipped_structural']}"
    )
    print(
        f"  Wrap: lines_wrapped={summary['lines_wrapped']}, "
        f"page_breaks={summary['page_breaks_inserted']}"
    )
    print(
        f"  Verify: data_bin_ok={v['data_bin_ok']} (unchanged={v['data_bin_unchanged']}), "
        f"sound_sdat_unchanged={v['sound_sdat_unchanged']}, "
        f"untouched_slots={v['untouched_slots_checked']} (mismatches={len(v['untouched_slot_mismatches'])}), "
        f"unknown_opcodes={v['unknown_opcodes']}, unmapped_chars={v['unmapped_chars']}, "
        f"op_arg_diffs={v['opcode_arg_diffs']}, "
        f"max_line_width={v['modified_max_line_width_px']}px, "
        f"line_overflows={v['modified_line_overflows']}, "
        f"box_overflows={v['modified_box_overflows']}, "
        f"script_errors={len(v['script_errors'])}"
    )
    for s in samples:
        print(f"  Sample [{s['loc']}]:")
        print(f"    DS: {s['before']}")
        print(f"    HD: {s['after']}")

    if not (
        summary["ported"] > 0
        and v["header_crc16_valid"]
        and v["data_bin_ok"]
        and v["sound_sdat_unchanged"]
        and v["arm9_ok"]
        and len(v["untouched_slot_mismatches"]) == 0
        and v["unknown_opcodes"] == 0
        and v["unmapped_chars"] == 0
        and op_diff_total == 0
        and v["modified_line_overflows"] == 0
        and v["modified_box_overflows"] == 0
        and not v["script_errors"]
    ):
        ok = False
        if v["overflow_samples"]:
            print("  Overflow samples:", v["overflow_samples"])
        for error in v["script_errors"][:20]:
            print("  Script error:", error)
    return ok


def main() -> int:
    mapping = json.loads((TOOLS_DIR / "mapping_usa.json").read_text(encoding="utf-8"))
    with ProcessPoolExecutor() as pool:
        results = [pool.submit(_build_and_report, key, game) for key, game in mapping["games"].items()]
        return 0 if all([r.result() for r in results]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
