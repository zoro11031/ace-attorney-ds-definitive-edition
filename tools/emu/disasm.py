#!/usr/bin/env python3
"""Disassemble the three original US arm9.bin files to output/emu/dis/<CODE>.s."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import arm9_patch  # noqa: E402
import nds  # noqa: E402

OUT = ROOT / "output" / "emu" / "dis"

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for code, spec in arm9_patch.SPECS.items():
        (OUT / f"{code}.bin").write_bytes(nds.read_arm9(ROOT / spec.rom_path))
        (OUT / "t.S").write_text(f'.arm\n.section .text,"ax"\n$a:\n.incbin "{OUT / code}.bin"\n')
        subprocess.check_call(["clang", "--target=armv5te-none-eabi", "-c", str(OUT / "t.S"), "-o", str(OUT / "t.o")])
        with (OUT / f"{code}.s").open("w") as f:
            subprocess.check_call(
                ["llvm-objdump", "-d", "--no-show-raw-insn", "--triple=armv6-none-eabi", "--adjust-vma=0x2000000", str(OUT / "t.o")], stdout=f)
