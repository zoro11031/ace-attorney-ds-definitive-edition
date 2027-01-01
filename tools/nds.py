"""Nintendo DS ROM (NitroFS) reader, repacker, and mes_all.bin helpers."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

_CRC16_MODBUS_POLY = 0xA001


@dataclass(frozen=True)
class NDSHeader:
    """Parsed subset of a Nintendo DS ROM header."""

    title: str
    game_code: str
    maker_code: str
    arm9_rom_offset: int
    arm9_entry_addr: int
    arm9_ram_addr: int
    arm9_size: int
    arm7_rom_offset: int
    arm7_entry_addr: int
    arm7_ram_addr: int
    arm7_size: int
    fnt_offset: int
    fnt_size: int
    fat_offset: int
    fat_size: int
    arm9_overlay_offset: int
    arm9_overlay_size: int
    arm7_overlay_offset: int
    arm7_overlay_size: int
    rom_size_used: int
    header_size: int
    header_crc16: int


def crc16_modbus(data: bytes | bytearray | memoryview) -> int:
    """Compute CRC-16/MODBUS (init 0xFFFF, reflected poly 0xA001)."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ _CRC16_MODBUS_POLY
            else:
                crc >>= 1
    return crc & 0xFFFF


def _load_rom(source: str | Path | bytes | bytearray) -> bytes:
    if isinstance(source, (bytes, bytearray)):
        return bytes(source)
    return Path(source).read_bytes()


def read_header(source: str | Path | bytes | bytearray) -> NDSHeader:
    """Parse the Nintendo DS header from a path or raw ROM bytes."""
    data = _load_rom(source) if not isinstance(source, (str, Path)) else None
    if data is None:
        with open(source, "rb") as f:
            data = f.read(0x200)
    if len(data) < 0x160:
        raise ValueError(f"ROM too short for NDS header: {len(data)} bytes")

    title = data[0x00:0x0C].split(b"\x00", 1)[0].decode("ascii", errors="replace")
    game_code = data[0x0C:0x10].decode("ascii", errors="replace")
    maker_code = data[0x10:0x12].decode("ascii", errors="replace")
    (
        arm9_rom_offset,
        arm9_entry_addr,
        arm9_ram_addr,
        arm9_size,
        arm7_rom_offset,
        arm7_entry_addr,
        arm7_ram_addr,
        arm7_size,
        fnt_offset,
        fnt_size,
        fat_offset,
        fat_size,
        arm9_ov_off,
        arm9_ov_sz,
        arm7_ov_off,
        arm7_ov_sz,
    ) = struct.unpack_from("<16I", data, 0x20)
    rom_size_used, header_size = struct.unpack_from("<2I", data, 0x80)
    (header_crc16,) = struct.unpack_from("<H", data, 0x15E)

    return NDSHeader(
        title=title,
        game_code=game_code,
        maker_code=maker_code,
        arm9_rom_offset=arm9_rom_offset,
        arm9_entry_addr=arm9_entry_addr,
        arm9_ram_addr=arm9_ram_addr,
        arm9_size=arm9_size,
        arm7_rom_offset=arm7_rom_offset,
        arm7_entry_addr=arm7_entry_addr,
        arm7_ram_addr=arm7_ram_addr,
        arm7_size=arm7_size,
        fnt_offset=fnt_offset,
        fnt_size=fnt_size,
        fat_offset=fat_offset,
        fat_size=fat_size,
        arm9_overlay_offset=arm9_ov_off,
        arm9_overlay_size=arm9_ov_sz,
        arm7_overlay_offset=arm7_ov_off,
        arm7_overlay_size=arm7_ov_sz,
        rom_size_used=rom_size_used,
        header_size=header_size,
        header_crc16=header_crc16,
    )


def _read_fat(data: bytes, hdr: NDSHeader) -> list[tuple[int, int]]:
    count = hdr.fat_size // 8
    entries: list[tuple[int, int]] = []
    for i in range(count):
        start, end = struct.unpack_from("<2I", data, hdr.fat_offset + i * 8)
        entries.append((start, end))
    return entries


def list_files(source: str | Path | bytes | bytearray) -> dict[str, int]:
    """Return mapping of NitroFS path -> FAT file ID."""
    data = _load_rom(source)
    hdr = read_header(data)
    fnt = data[hdr.fnt_offset : hdr.fnt_offset + hdr.fnt_size]
    files: dict[str, int] = {}

    def _walk(dir_id: int, prefix: str) -> None:
        idx = dir_id & 0x0FFF
        entry_off, first_file_id, _ = struct.unpack_from("<IHH", fnt, idx * 8)
        pos = entry_off
        file_id = first_file_id
        while pos < len(fnt):
            type_len = fnt[pos]
            pos += 1
            if type_len == 0:
                break
            is_dir = bool(type_len & 0x80)
            name_len = type_len & 0x7F
            name = fnt[pos : pos + name_len].decode("ascii", errors="replace")
            pos += name_len
            full_path = f"{prefix}{name}"
            if is_dir:
                (sub_dir_id,) = struct.unpack_from("<H", fnt, pos)
                pos += 2
                _walk(sub_dir_id, f"{full_path}/")
            else:
                files[full_path] = file_id
                file_id += 1

    _walk(0xF000, "")
    return files


def read_file(source: str | Path | bytes | bytearray, name_or_id: str | int) -> bytes:
    """Read a NitroFS file by path or numeric FAT file ID."""
    data = _load_rom(source)
    hdr = read_header(data)
    fat = _read_fat(data, hdr)
    if isinstance(name_or_id, int):
        file_id = name_or_id
    else:
        files = list_files(data)
        if name_or_id not in files:
            raise FileNotFoundError(
                f"NitroFS file {name_or_id!r} not found (available: {sorted(files)})"
            )
        file_id = files[name_or_id]
    if not (0 <= file_id < len(fat)):
        raise IndexError(f"FAT file ID out of range: {file_id} (count={len(fat)})")
    start, end = fat[file_id]
    return data[start:end]


def read_arm9(source: str | Path | bytes | bytearray) -> bytes:
    """Read the uncompressed ARM9 binary from a DS ROM."""
    data = _load_rom(source)
    hdr = read_header(data)
    return data[hdr.arm9_rom_offset : hdr.arm9_rom_offset + hdr.arm9_size]


def _align_up(value: int, alignment: int) -> int:
    rem = value % alignment
    return value if rem == 0 else value + (alignment - rem)


def repack_rom(
    src_nds: str | Path,
    dst_nds: str | Path,
    replacements: dict[str, bytes],
    arm9: bytes | None = None,
    *,
    align: int = 0x200,
) -> NDSHeader:
    """Repack a Nintendo DS ROM with replaced NitroFS files and optional ARM9.

    Preserves the header, ARM9/ARM7/FNT/FAT layout, relocates NitroFS file data
    starting at the original first-file offset (aligned to `align`), updates
    FAT offsets/sizes, ROM used size (0x80), and header CRC16 (0x15E).
    """
    src_data = bytearray(Path(src_nds).read_bytes())
    hdr = read_header(src_data)
    fat = _read_fat(src_data, hdr)
    files = list_files(src_data)

    # Resolve replacement keys (paths or decimal IDs) to FAT file IDs.
    id_replacements: dict[int, bytes] = {}
    for key, payload in replacements.items():
        if key in files:
            fid = files[key]
        elif isinstance(key, str) and key.isdigit() and 0 <= int(key) < len(fat):
            fid = int(key)
        else:
            raise FileNotFoundError(f"NitroFS file {key!r} not found in {src_nds}")
        id_replacements[fid] = bytes(payload)

    # Replace ARM9 if requested.
    if arm9 is not None:
        arm9_bytes = bytes(arm9)
        if len(arm9_bytes) > hdr.arm9_size:
            raise ValueError(
                f"New ARM9 ({len(arm9_bytes)} bytes) exceeds original ARM9 slot "
                f"({hdr.arm9_size} bytes)"
            )
        src_data[hdr.arm9_rom_offset : hdr.arm9_rom_offset + len(arm9_bytes)] = arm9_bytes
        if len(arm9_bytes) < hdr.arm9_size:
            pad_len = hdr.arm9_size - len(arm9_bytes)
            src_data[hdr.arm9_rom_offset + len(arm9_bytes) : hdr.arm9_rom_offset + hdr.arm9_size] = (
                b"\x00" * pad_len
            )
        struct.pack_into("<I", src_data, 0x2C, len(arm9_bytes))

    # Extract all file payloads and rebuild the NitroFS data region.
    if fat:
        data_start = min(start for start, _ in fat)
        data_start = _align_up(data_start, align)
        # Preserve original FAT order when laying out files.
        order = sorted(range(len(fat)), key=lambda i: (fat[i][0], i))
        out = bytearray(src_data[:data_start])
        new_fat: list[tuple[int, int]] = [(0, 0)] * len(fat)

        for fid in order:
            orig_start, orig_end = fat[fid]
            payload = id_replacements.get(fid, bytes(src_data[orig_start:orig_end]))
            cur = _align_up(len(out), align)
            if cur > len(out):
                out.extend(b"\xFF" * (cur - len(out)))
            out.extend(payload)
            new_fat[fid] = (cur, cur + len(payload))

        rom_used = len(out)
        # Write updated FAT entries.
        for fid, (start, end) in enumerate(new_fat):
            struct.pack_into("<2I", out, hdr.fat_offset + fid * 8, start, end)
    else:
        out = bytearray(src_data)
        rom_used = hdr.rom_size_used

    # Pad to original ROM size (or next power of 2 if larger).
    target_size = len(src_data)
    while target_size < rom_used:
        target_size *= 2
    if len(out) < target_size:
        out.extend(b"\xFF" * (target_size - len(out)))

    # Update ROM used size (0x80) and header CRC16 (0x15E over 0x000..0x15D).
    struct.pack_into("<I", out, 0x80, rom_used)
    crc = crc16_modbus(out[:0x15E])
    struct.pack_into("<H", out, 0x15E, crc)

    Path(dst_nds).write_bytes(out)
    return read_header(out)


def unpack_mes_all(data: bytes | bytearray) -> list[bytes]:
    """Unpack raw (still LZ10-compressed) entries from a mes_all.bin archive."""
    buf = bytes(data)
    if len(buf) < 4:
        raise ValueError(f"mes_all.bin too short: {len(buf)} bytes")
    (count,) = struct.unpack_from("<I", buf, 0)
    header_end = 4 + count * 8
    if header_end > len(buf):
        raise ValueError(
            f"mes_all.bin header exceeds buffer: need {header_end}, got {len(buf)}"
        )
    entries: list[bytes] = []
    for i in range(count):
        off, size = struct.unpack_from("<2I", buf, 4 + i * 8)
        if off + size > len(buf):
            raise ValueError(
                f"mes_all.bin entry {i} out of bounds: off=0x{off:x}, size=0x{size:x}, total=0x{len(buf):x}"
            )
        entries.append(buf[off : off + size])
    return entries


def pack_mes_all(entries: list[bytes], *, align: int = 4) -> bytes:
    """Pack raw (LZ10-compressed) entries into a mes_all.bin archive."""
    count = len(entries)
    header_size = 4 + count * 8
    out = bytearray(header_size)
    struct.pack_into("<I", out, 0, count)

    for i, entry in enumerate(entries):
        if align > 1:
            pad_to = _align_up(len(out), align)
            if pad_to > len(out):
                out.extend(b"\x00" * (pad_to - len(out)))
        off = len(out)
        out.extend(entry)
        struct.pack_into("<2I", out, 4 + i * 8, off, len(entry))

    if align > 1:
        pad_to = _align_up(len(out), align)
        if pad_to > len(out):
            out.extend(b"\x00" * (pad_to - len(out)))

    return bytes(out)
