"""Scriptable headless DS for reverse engineering and runtime checks.

    from tools.emu.ds import DS
    ds = DS("output/usa/....nds")
    ds.run(600); ds.press("A"); ds.tap(200, 170); ds.shot("/path/x.png")

Build the library first: python3 tools/emu/build.py. One DS per process.
"""

from __future__ import annotations

import ctypes as C
import struct
from pathlib import Path

LIB = Path(__file__).resolve().parents[2] / "output" / "emu" / "libdsharness.so"
KEYS = {k: 1 << i for i, k in enumerate("A B SELECT START RIGHT LEFT UP DOWN R L X Y".split())}


class _Event(C.Structure):
    _fields_ = [(n, C.c_uint32) for n in ("kind", "pc", "addr", "val", "size", "frame")] + [
        ("regs", C.c_uint32 * 16)
    ]


class DS:
    def __init__(self, rom: str | Path, sav: bytes | None = None):
        self.lib = C.CDLL(str(LIB))
        self.lib.ds_state_save.restype = C.c_uint32
        self.lib.ds_events.restype = C.c_uint32
        self.lib.ds_save_len.restype = C.c_uint32
        rc = self.lib.ds_open(str(rom).encode(), sav, len(sav) if sav else 0)
        if rc:
            raise RuntimeError(f"ds_open failed: {rc}")

    # --- input and time ---
    def run(self, frames: int = 1, keys: str = "", touch: tuple[int, int] | None = None) -> None:
        """Run frames with keys held ("A+LEFT") and/or a touch position held."""
        mask = sum(KEYS[k] for k in keys.split("+") if k)
        x, y = touch if touch else (-1, -1)
        for _ in range(frames):
            self.lib.ds_frame(mask, x, y)

    def press(self, keys: str, hold: int = 4, after: int = 20) -> None:
        self.run(hold, keys)
        self.run(after)

    def tap(self, x: int, y: int, hold: int = 4, after: int = 20) -> None:
        self.run(hold, touch=(x, y))
        self.run(after)

    # --- output ---
    def screen(self):
        """Return a 256x384 RGB image, top screen first."""
        from PIL import Image

        buf = C.create_string_buffer(256 * 384 * 4)
        self.lib.ds_screen(buf)
        return Image.frombytes("RGB", (256, 384), buf.raw, "raw", "BGRX")

    def shot(self, path: str | Path) -> None:
        self.screen().save(path)

    # --- memory (ARM9 bus view, including TCM, I/O, palette, VRAM, OAM) ---
    def read(self, addr: int, size: int) -> bytes:
        buf = C.create_string_buffer(size)
        self.lib.ds_read(C.c_uint32(addr), buf, size)
        return buf.raw

    def write(self, addr: int, data: bytes) -> None:
        self.lib.ds_write(C.c_uint32(addr), data, len(data))

    def u8(self, addr: int) -> int:
        return self.read(addr, 1)[0]

    def u16(self, addr: int) -> int:
        return struct.unpack("<H", self.read(addr, 2))[0]

    def u32(self, addr: int) -> int:
        return struct.unpack("<I", self.read(addr, 4))[0]

    def vram_bank(self, bank: str) -> tuple[int, bytes]:
        """Return (VRAMCNT, raw contents) for bank "A".."I"."""
        i = "ABCDEFGHI".index(bank)
        size = [0x20000] * 4 + [0x10000, 0x4000, 0x4000, 0x8000, 0x4000]
        buf = C.create_string_buffer(size[i])
        cnt = self.lib.ds_vram_bank(i, buf, size[i])
        return cnt, buf.raw

    # --- cartridge save and savestates ---
    def sav(self) -> bytes:
        buf = C.create_string_buffer(self.lib.ds_save_len())
        self.lib.ds_save_get(buf)
        return buf.raw

    def state(self) -> bytes:
        buf = C.create_string_buffer(32 << 20)
        n = self.lib.ds_state_save(buf, len(buf))
        if not n:
            raise RuntimeError("savestate failed")
        return buf.raw[:n]

    def load_state(self, blob: bytes) -> None:
        """Load a state made with the same ROM file."""
        if self.lib.ds_state_load(C.create_string_buffer(blob, len(blob)), len(blob)):
            raise RuntimeError("load state failed")

    # --- tracing: hits are recorded and execution continues ---
    def trace_exec(self, *pcs: int) -> None:
        for pc in pcs:
            self.lib.ds_break(C.c_uint32(pc))

    def watch(self, addr: int, size: int = 1, mode: str = "w") -> None:
        """Record CPU reads ("r") and/or writes ("w"). DMA is not recorded."""
        self.lib.ds_watch(C.c_uint32(addr), C.c_uint32(addr + size), ("r" in mode) | ("w" in mode) * 2)

    def coverage(self, lo: int, hi: int, step) -> set[int]:
        """Return the ARM instruction addresses in [lo, hi) executed while step() runs."""
        self.lib.ds_cov_start(C.c_uint32(lo), C.c_uint32(hi))
        step()
        buf = C.create_string_buffer((hi - lo) >> 2)
        self.lib.ds_cov_get(buf)
        return {lo + i * 4 for i, hit in enumerate(buf.raw) if hit}

    def clear_hooks(self) -> None:
        self.lib.ds_clear_hooks()

    def events(self, cap: int = 100000) -> list[dict]:
        """Drain recorded hits. For exec hits, regs hold values before the instruction."""
        arr = (_Event * cap)()
        n = self.lib.ds_events(arr, cap)
        return [
            {"kind": ("exec", "read", "write")[e.kind], "pc": e.pc, "addr": e.addr, "val": e.val,
             "size": e.size, "frame": e.frame, "r": list(e.regs)}
            for e in arr[:n]
        ]
