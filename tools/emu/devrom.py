#!/usr/bin/env python3
"""Build a test ROM from the current asm/ and tools/ sources in a few seconds.

    python3 tools/emu/devrom.py AGYE /path/to/out.nds

Takes mes_all.bin and data.bin from the last full build in output/usa and
patches a fresh ARM9. For releases, use tools/build_usa_roms.py.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import arm9_patch  # noqa: E402
import nds  # noqa: E402


def build(code: str, out: str | Path) -> Path:
    spec = arm9_patch.SPECS[code]
    src = ROOT / spec.rom_path
    built = (ROOT / "output" / "usa" / f"{src.stem} (Definitive Edition).nds").read_bytes()
    files = {name: nds.read_file(built, name) for name in ("mes_all.bin", "data.bin")}
    arm9, _ = arm9_patch.patch_arm9(nds.read_arm9(src), code)
    arm9 = arm9_patch.set_script_id(arm9, files["mes_all.bin"])
    arm9_patch.repack_rom_extended_arm9(src, out, files, arm9)
    return Path(out)


if __name__ == "__main__":
    print(build(sys.argv[1], sys.argv[2]))
