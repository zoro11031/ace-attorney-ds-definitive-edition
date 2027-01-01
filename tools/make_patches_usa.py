#!/usr/bin/env python3
"""Generate and verify distributable US .xdelta and .bps patches."""

from __future__ import annotations

import hashlib
import os
from concurrent.futures import ProcessPoolExecutor
import sys
import zlib
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
ROOT_DIR = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import make_patches

SRC_DIR = ROOT_DIR / "Phoenix-Wright-DS-USA"
OUT_DIR = ROOT_DIR / "output" / "usa"
PATCH_DIR = OUT_DIR / "patches"

ROMS_USA: list[tuple[str, str, str, str]] = [
    (
        "AA1",
        "AGYE",
        "Phoenix Wright - Ace Attorney (USA).nds",
        "Phoenix Wright - Ace Attorney (USA) (Definitive Edition).nds",
    ),
    (
        "JFA",
        "A2GE",
        "Phoenix Wright - Ace Attorney - Justice for All (USA).nds",
        "Phoenix Wright - Ace Attorney - Justice for All (USA) (Definitive Edition).nds",
    ),
    (
        "T&T",
        "YG3E",
        "Phoenix Wright - Ace Attorney - Trials and Tribulations (USA).nds",
        "Phoenix Wright - Ace Attorney - Trials and Tribulations (USA) (Definitive Edition).nds",
    ),
]


def _hashes(data: bytes) -> dict[str, str]:
    return {
        "crc32": f"{zlib.crc32(data) & 0xFFFFFFFF:08X}",
        "md5": hashlib.md5(data).hexdigest().upper(),
        "sha256": hashlib.sha256(data).hexdigest().upper(),
    }


def _check_vcdiff_window_limit(patch: bytes, max_bytes: int = 8 * 1024 * 1024) -> int:
    """Return max combined source_segment_length + target_window_length across windows."""
    if len(patch) < 5 or patch[:4] != b"\xd6\xc3\xc4\x00":
        raise ValueError("Invalid VCDIFF header")
    pos = 5
    max_combined = 0
    while pos < len(patch):
        win_ind = patch[pos]
        pos += 1
        seg_len = 0
        if win_ind & make_patches.VCD_SOURCE:
            seg_len, pos = make_patches._vcd_decode_varint(patch, pos)
            _, pos = make_patches._vcd_decode_varint(patch, pos)
        delta_len, pos = make_patches._vcd_decode_varint(patch, pos)
        delta_end = pos + delta_len
        tgt_win_len, pos = make_patches._vcd_decode_varint(patch, pos)
        combined = seg_len + tgt_win_len
        if combined > max_combined:
            max_combined = combined
        if combined > max_bytes:
            raise ValueError(f"VCDIFF window exceeds {max_bytes} bytes: {combined}")
        pos = delta_end
    return max_combined


def _make_game(entry: tuple[str, str, str, str]) -> list[str]:
    """Write and verify both patches for one game. Return its README lines."""
    label, code, src_name, dst_name = entry
    src_path = SRC_DIR / src_name
    dst_path = OUT_DIR / dst_name
    stem = os.path.splitext(dst_name)[0]
    xdelta_path = PATCH_DIR / f"{stem}.xdelta"
    bps_path = PATCH_DIR / f"{stem}.bps"

    src = src_path.read_bytes()
    dst = dst_path.read_bytes()
    src_h = _hashes(src)
    dst_h = _hashes(dst)

    xd = make_patches.encode_xdelta(src, dst)
    max_win = _check_vcdiff_window_limit(xd)
    xd_dec = make_patches.apply_xdelta(src, xd)
    if _hashes(xd_dec)["sha256"] != dst_h["sha256"]:
        raise RuntimeError(f"xdelta SHA-256 round-trip failed for {label} ({code})")
    xdelta_path.write_bytes(xd)

    bp = make_patches.encode_bps(src, dst)
    bp_dec = make_patches.apply_bps(src, bp)
    if _hashes(bp_dec)["sha256"] != dst_h["sha256"]:
        raise RuntimeError(f"bps SHA-256 round-trip failed for {label} ({code})")
    bps_path.write_bytes(bp)

    print(
        f"{label} ({code}): xdelta={len(xd):,} B (max_win={max_win:,} B), "
        f"bps={len(bp):,} B, sha256={dst_h['sha256']}"
    )
    if len(xd) >= 5 * 1024 * 1024 or len(bp) >= 5 * 1024 * 1024:
        raise RuntimeError(f"Patch exceeded 5 MB limit for {label} ({code})")

    return (
        [
            f"{label} ({code})",
            f"  Base ROM:     {src_name}",
            f"  Base CRC32:   {src_h['crc32']}",
            f"  Base MD5:     {src_h['md5']}",
            f"  Base SHA-256: {src_h['sha256']}",
            f"  Patch files:  {stem}.xdelta ({len(xd):,} bytes)",
            f"                {stem}.bps ({len(bp):,} bytes)",
            f"  Out CRC32:    {dst_h['crc32']}",
            f"  Out SHA-256:  {dst_h['sha256']}",
            "",
        ]
    )


def main() -> int:
    PATCH_DIR.mkdir(parents=True, exist_ok=True)
    readme_lines = [
        "Ace Attorney DS: Definitive Edition 1.0.2 (USA)",
        "========================================================================",
        "",
        "You need only a US ROM and its patch. The HD Trilogy is not required.",
        "",
        "These patches port the revised English dialogue scripts from the PC HD Trilogy",
        "into the North American Nintendo DS ROMs and add the following QoL updates:",
        "- The Capcom logo at startup is skipped.",
        "- Options screen on the title screen, with these settings:",
        "  - Quality of Life (On/Off): Turns the backlog, the Examine icons, and\n"
        "    saving without quitting on or off.",
        "  - Text Speed (Normal/1.5x/2x/3x/4x/Instant)",
        "  - Autoplay (On/Off): Advances dialogue without a button press. Turning it on\n"
        "    sets Text Speed to Normal.",
        "  - Hold B to Skip (All/Read): Skips all text, or only text already read.",
        "  - Unlock All Episodes (Yes/No)",
        "- Examine: an icon shows when the cursor is over something to examine, and a check",
        "  shows when it has been examined.",
        "- You can save without quitting. After a save, the game asks if you want to return\n"
        "  to the title screen.",
        "- Press SELECT to read a backlog of the last 32 text boxes.",
        "- Topics, locations, choices, and Court Record text use the revised HD wording.",
        "  Typos and wrong details that remained in the HD version are corrected.",
        "- Settings are kept in an unused part of the save file.",
        "",
        "Save files:",
        "- Before you change the ROM, save at the end of a chapter.",
        "- If a save was made in the middle of a chapter with the original ROM, or with a",
        "  version of the patch that has different text, a warning is shown when you select",
        "  Continue. If you continue, the chapter starts from the beginning.",
        "",
        "Patch formats:",
        "- .xdelta (RFC 3284 VCDIFF with Adler-32 checksums): Delta Patcher, xdelta3,",
        "  or RomPatcher.js.",
        "- .bps (Beat Patch System with CRC32 checksums): Flips or RomPatcher.js.",
        "",
        "Required Base ROMs and Expected Outputs",
        "---------------------------------------",
        "",
    ]

    with ProcessPoolExecutor() as pool:
        for lines in pool.map(_make_game, ROMS_USA):
            readme_lines.extend(lines)

    readme_path = PATCH_DIR / "README.txt"
    readme_path.write_text("\n".join(readme_lines), encoding="utf-8")
    print(f"Wrote {readme_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
