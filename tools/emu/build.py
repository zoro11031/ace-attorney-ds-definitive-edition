#!/usr/bin/env python3
"""Build the headless melonDS 1.1 test harness (output/emu/libdsharness.so).

Clones the melonDS source into output/emu/melonDS when it is missing, adds
execution and data watch hooks to the ARM9 interpreter, and compiles the core
without the JIT, OpenGL, or Qt frontend. Needs git and g++.
"""

from __future__ import annotations

import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent.parent / "output" / "emu"
SRC = OUT / "melonDS" / "src"
OBJ = OUT / "obj"
LIB = OUT / "libdsharness.so"

CORE = """ARCodeFile ARDatabaseDAT AREngine ARM ARMInterpreter ARMInterpreter_ALU
ARMInterpreter_Branch ARMInterpreter_LoadStore CP15 CRC32 DMA DMA_Timings DSi DSi_AES
DSi_Camera DSi_DSP DSi_I2C DSi_I2S DSi_NAND DSi_NDMA DSi_NWifi DSi_SD DSi_SPI_TSC FATIO
FATStorage FIFO GBACart GBACartMotionPak GPU GPU2D GPU2D_Soft GPU3D GPU3D_Soft
GPU3D_Texcache Mic NDS NDSCart NDSCartR4 ROMList FreeBIOS RTC Savestate SPI SPI_Firmware
SPU Utils Wifi WifiAP DSP_HLE/UcodeBase DSP_HLE/AACUcode DSP_HLE/G711Ucode
DSP_HLE/GraphicsUcode""".split()
CSRC = """fatfs/ff.c fatfs/ffsystem.c fatfs/ffunicode.c sha1/sha1.c tiny-AES-c/aes.c
xxhash/xxhash.c blip-buf/blip_buf.c""".split()
TEAKRA = """ahbm apbp btdmp disassembler dma timer memory_interface mmio parser processor
teakra""".split()

HOOK_DECL = """
// dsharness hooks
extern int g_exec_hooks, g_data_hooks;
extern void harness_exec(melonDS::ARM* cpu, melonDS::u32 pc);
extern void harness_data(melonDS::ARM* cpu, melonDS::u32 addr, melonDS::u32 val, int size, int write);
"""


def _patch_sources() -> None:
    arm = SRC / "ARM.cpp"
    text = arm.read_text()
    if "dsharness" not in text:
        head = "namespace melonDS\n{"
        text = text.replace(head, HOOK_DECL + head, 1)
        old = (
            "                // prefetch\n                R[15] += 4;\n"
            "                CurInstr = NextInstr[0];\n                NextInstr[0] = NextInstr[1];\n"
            "                NextInstr[1] = CodeRead32(R[15], false);\n"
        )
        assert text.count(old) == 1
        text = text.replace(old, "                if (g_exec_hooks) harness_exec(this, R[15] - 4);\n" + old)
        arm.write_text(text)

    cp15 = SRC / "CP15.cpp"
    text = cp15.read_text()
    if "dsharness" not in text:
        head = "namespace melonDS\n{"
        assert head in text
        text = text.replace(head, HOOK_DECL + head, 1)
        for size, name in ((1, "8"), (2, "16"), (4, "32"), (4, "32S")):
            ctype = "u32" if size == 4 else f"u{size * 8}"
            sig = f"void ARMv5::DataWrite{name}(u32 addr, {ctype} val)\n{{\n"
            assert text.count(sig) == 1, sig
            text = text.replace(sig, sig + f"    if (g_data_hooks) harness_data(this, addr, val, {size}, 1);\n")
            sig = f"void ARMv5::DataRead{name}(u32 addr, u32* val)\n{{\n"
            assert text.count(sig) == 1, sig
            text = text.replace(sig, sig + f"    if (g_data_hooks) harness_data(this, addr, 0, {size}, 0);\n")
        cp15.write_text(text)

    (SRC / "version.h").write_text(
        '#pragma once\n#define MELONDS_URL ""\n#define MELONDS_VERSION_BASE "1.1"\n'
        '#define MELONDS_VERSION_SUFFIX ""\n#define MELONDS_VERSION "1.1"\n'
    )


def _compile(job: tuple[Path, Path, list[str]]) -> Path:
    src, obj, flags = job
    if not obj.exists() or obj.stat().st_mtime < src.stat().st_mtime:
        obj.parent.mkdir(parents=True, exist_ok=True)
        subprocess.check_call(flags + ["-c", str(src), "-o", str(obj)])
    return obj


def build() -> Path:
    if not SRC.exists():
        OUT.mkdir(parents=True, exist_ok=True)
        subprocess.check_call(
            ["git", "clone", "--depth", "1", "--branch", "1.1",
             "https://github.com/melonDS-emu/melonDS.git", str(SRC.parent)]
        )
    _patch_sources()
    common = ["-O2", "-fPIC", "-fwrapv", "-w", f"-I{SRC}", f"-I{SRC}/teakra/include"]
    cxx = ["g++", "-std=c++17", *common]
    jobs = [(SRC / f"{n}.cpp", OBJ / f"{n}.o", cxx) for n in CORE if (SRC / f"{n}.cpp").exists()]
    jobs += [(SRC / n, OBJ / f"{n}.o", ["gcc", *common]) for n in CSRC]
    jobs += [
        (SRC / "teakra/src" / f"{n}.cpp", OBJ / "teakra" / f"{n}.o", [*cxx, f"-I{SRC}/teakra/src"])
        for n in TEAKRA
    ]
    jobs.append((HERE / "harness.cpp", OBJ / "harness.o", cxx))
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        objs = list(pool.map(_compile, jobs))
    subprocess.check_call(["g++", "-shared", "-o", str(LIB), *map(str, objs), "-lpthread"])
    return LIB


if __name__ == "__main__":
    print(build())
