"""Encode and apply .xdelta (RFC 3284 VCDIFF) and .bps (BPS1) patches."""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from typing import Iterator

# 2 MB target window + 256 KB source margin keeps every VCDIFF window's combined
# source_segment_length + target_window_length well under xdelta3's 8 MB default limit.
VCDIFF_TARGET_WINDOW = 0x200000
VCDIFF_SOURCE_MARGIN = 0x40000

VCD_SOURCE = 0x01
VCD_ADLER32 = 0x04
# Block-level fast matcher parameters.
HASH_BLOCK = 32
MIN_COPY_LEN = 16


@dataclass(frozen=True)
class PatchOp:
    """Generic delta operation against a source buffer."""

    kind: str  # "copy" | "add"
    src_off: int  # valid when kind == "copy"
    length: int
    data: bytes = b""  # valid when kind == "add"


def _extend_match_forward(src: bytes, s_pos: int, tgt: bytes, t_pos: int, max_len: int) -> int:
    """Return length of matching prefix starting at src[s_pos:] and tgt[t_pos:]."""
    limit = min(max_len, len(src) - s_pos, len(tgt) - t_pos)
    if limit <= 0:
        return 0
    # Fast exponential/chunked comparison before single-byte tail.
    step = 4096
    matched = 0
    while matched + step <= limit and src[s_pos + matched : s_pos + matched + step] == tgt[t_pos + matched : t_pos + matched + step]:
        matched += step
    step = 64
    while matched + step <= limit and src[s_pos + matched : s_pos + matched + step] == tgt[t_pos + matched : t_pos + matched + step]:
        matched += step
    while matched < limit and src[s_pos + matched] == tgt[t_pos + matched]:
        matched += 1
    return matched


def _compute_ops(src: bytes, tgt: bytes, *, src_base: int = 0) -> list[PatchOp]:
    """Compute a compact sequence of COPY (from `src`) and ADD operations to build `tgt`.

    All emitted COPY `src_off` values are relative to `src` (add `src_base` if needed).
    """
    src_len = len(src)
    tgt_len = len(tgt)
    if tgt_len == 0:
        return []

    # Fast path: identical window.
    if tgt_len <= src_len and src[:tgt_len] == tgt:
        return [PatchOp("copy", src_base, tgt_len)]

    ops: list[PatchOp] = []
    index: dict[bytes, list[int]] | None = None

    def _get_index() -> dict[bytes, list[int]]:
        nonlocal index
        if index is None:
            idx: dict[bytes, list[int]] = {}
            limit = src_len - HASH_BLOCK
            # Stride by HASH_BLOCK (32 bytes) for fast build and low memory.
            # For any match >= 64 bytes, at least one aligned 32-byte block matches.
            for off in range(0, limit + 1, HASH_BLOCK):
                key = src[off : off + HASH_BLOCK]
                bucket = idx.get(key)
                if bucket is None:
                    idx[key] = [off]
                elif len(bucket) < 8:
                    bucket.append(off)
            index = idx
        return index

    def _emit_add(buf: bytearray) -> None:
        if buf:
            ops.append(PatchOp("add", 0, len(buf), bytes(buf)))
            buf.clear()

    t_pos = 0
    add_buf = bytearray()
    # Track last predicted source offset (handles zero-shift and constant-shift runs in O(1)).
    hint_s_pos = 0

    while t_pos < tgt_len:
        # 1. Try hint offset first (covers identical regions and shifted NitroFS files instantly).
        if 0 <= hint_s_pos <= src_len - MIN_COPY_LEN and src[hint_s_pos : hint_s_pos + MIN_COPY_LEN] == tgt[t_pos : t_pos + MIN_COPY_LEN]:
            m_len = _extend_match_forward(src, hint_s_pos, tgt, t_pos, tgt_len - t_pos)
            _emit_add(add_buf)
            ops.append(PatchOp("copy", src_base + hint_s_pos, m_len))
            t_pos += m_len
            hint_s_pos += m_len
            continue

        # 2. Try hash-table lookup using current 32-byte block.
        best_s = -1
        best_len = 0
        if t_pos + HASH_BLOCK <= tgt_len and src_len >= HASH_BLOCK:
            idx = _get_index()
            # Probe current position (for matches aligned to source 32-byte stride).
            key = tgt[t_pos : t_pos + HASH_BLOCK]
            cands = idx.get(key)
            if cands:
                for cand in cands:
                    m_len = _extend_match_forward(src, cand, tgt, t_pos, tgt_len - t_pos)
                    if m_len > best_len:
                        best_len = m_len
                        best_s = cand
                        if best_len >= 4096:
                            break
            # Also probe a small shift-aligned offset if exact key missed (handles unaligned NitroFS shifts).
            if best_len < HASH_BLOCK:
                # Look ahead up to HASH_BLOCK bytes for a source-aligned match and walk backward.
                for skip in range(1, min(HASH_BLOCK, tgt_len - t_pos - HASH_BLOCK + 1)):
                    k2 = tgt[t_pos + skip : t_pos + skip + HASH_BLOCK]
                    c2 = idx.get(k2)
                    if not c2:
                        continue
                    for cand in c2:
                        # Walk backward up to `skip` bytes.
                        b = 0
                        while b < skip and cand - b - 1 >= 0 and src[cand - b - 1] == tgt[t_pos + skip - b - 1]:
                            b += 1
                        s_start = cand - b
                        t_start = t_pos + skip - b
                        if t_start == t_pos:
                            m_len = _extend_match_forward(src, s_start, tgt, t_start, tgt_len - t_start)
                            if m_len > best_len:
                                best_len = m_len
                                best_s = s_start
                    if best_len >= HASH_BLOCK:
                        break

        if best_len >= MIN_COPY_LEN:
            _emit_add(add_buf)
            ops.append(PatchOp("copy", src_base + best_s, best_len))
            t_pos += best_len
            hint_s_pos = best_s + best_len
            continue

        # 3. Literal byte; advance by 1 (or jump faster on long mismatched runs when we check stride).
        add_buf.append(tgt[t_pos])
        t_pos += 1
        hint_s_pos += 1

    _emit_add(add_buf)
    return ops


# ---------------------------------------------------------------------------
# RFC 3284 VCDIFF (.xdelta) encoder & decoder
# ---------------------------------------------------------------------------


def _vcd_encode_varint(n: int) -> bytes:
    if n < 0:
        raise ValueError(f"Negative VCDIFF varint: {n}")
    buf = bytearray([n & 0x7F])
    n >>= 7
    while n:
        buf.append(0x80 | (n & 0x7F))
        n >>= 7
    buf.reverse()
    return bytes(buf)


def _vcd_decode_varint(data: bytes | memoryview, pos: int) -> tuple[int, int]:
    val = 0
    while True:
        b = data[pos]
        pos += 1
        val = (val << 7) | (b & 0x7F)
        if not (b & 0x80):
            return val, pos


def encode_xdelta(src: bytes, tgt: bytes) -> bytes:
    """Encode `src -> tgt` as a standards-compliant RFC 3284 VCDIFF (.xdelta) patch.

    Uses standard RFC 3284 default code table, `VCD_SOURCE | VCD_ADLER32` windows,
    no secondary compression, and `COPY` mode 0 (`VCD_SELF`).
    """
    out = bytearray(b"\xd6\xc3\xc4\x00\x00")  # Magic, version 0, hdr_indicator 0

    src_len = len(src)
    tgt_len = len(tgt)

    # First check if a single source shift aligns trailing files (e.g. sound_data.sdat shifted by +2.5 KB).
    # We compute a generous source window per 4 MB target window; for any window near the end
    # where the ROM shrinks/grows, also track the last matched source offset as a running cursor.
    src_cursor = 0
    for t_start in range(0, tgt_len, VCDIFF_TARGET_WINDOW):
        t_end = min(tgt_len, t_start + VCDIFF_TARGET_WINDOW)
        t_win = tgt[t_start:t_end]
        t_win_len = len(t_win)

        s_start = max(0, min(src_cursor, t_start) - VCDIFF_SOURCE_MARGIN)
        s_end = min(src_len, max(src_cursor, t_end) + VCDIFF_SOURCE_MARGIN)
        if s_start >= s_end:
            s_start = 0
            s_end = 0
        s_win = src[s_start:s_end]

        ops = _compute_ops(s_win, t_win, src_base=0)

        # Advance cursor to track NitroFS offset shifts across consecutive windows.
        for op in reversed(ops):
            if op.kind == "copy":
                src_cursor = s_start + op.src_off + op.length
                break

        data_sec = bytearray()
        inst_sec = bytearray()
        addr_sec = bytearray()

        for op in ops:
            if op.kind == "add":
                n = op.length
                data_sec.extend(op.data)
                if 1 <= n <= 17:
                    # RFC 3284 default code table: opcode (1 + n) encodes ADD size n.
                    inst_sec.append(1 + n)
                else:
                    inst_sec.append(1)  # ADD size 0 -> explicit size varint
                    inst_sec.extend(_vcd_encode_varint(n))
            else:
                n = op.length
                if 4 <= n <= 18:
                    # RFC 3284 default code table: opcode (16 + n) encodes COPY mode 0 size n.
                    inst_sec.append(16 + n)
                else:
                    inst_sec.append(19)  # COPY mode 0 size 0 -> explicit size varint
                    inst_sec.extend(_vcd_encode_varint(n))
                addr_sec.extend(_vcd_encode_varint(op.src_off))

        adler = zlib.adler32(t_win) & 0xFFFFFFFF

        delta_body = bytearray()
        delta_body.extend(_vcd_encode_varint(t_win_len))
        delta_body.append(0x00)  # delta_indicator = 0 (uncompressed sections)
        delta_body.extend(_vcd_encode_varint(len(data_sec)))
        delta_body.extend(_vcd_encode_varint(len(inst_sec)))
        delta_body.extend(_vcd_encode_varint(len(addr_sec)))
        delta_body.extend(struct.pack(">I", adler))
        delta_body.extend(data_sec)
        delta_body.extend(inst_sec)
        delta_body.extend(addr_sec)

        out.append(VCD_SOURCE | VCD_ADLER32)
        out.extend(_vcd_encode_varint(len(s_win)))
        out.extend(_vcd_encode_varint(s_start))
        out.extend(_vcd_encode_varint(len(delta_body)))
        out.extend(delta_body)

    return bytes(out)


def apply_xdelta(src: bytes, patch: bytes) -> bytes:
    """Apply an RFC 3284 VCDIFF (.xdelta) patch using the subset produced by `encode_xdelta`.

    Validates magic, header indicators, instruction bounds, window lengths, and Adler-32 checksums.
    """
    if len(patch) < 5 or patch[:4] != b"\xd6\xc3\xc4\x00":
        raise ValueError("Invalid VCDIFF header magic or version")
    hdr_ind = patch[4]
    if hdr_ind != 0:
        raise ValueError(f"Unsupported VCDIFF hdr_indicator: 0x{hdr_ind:02x}")

    pos = 5
    out = bytearray()
    patch_len = len(patch)

    while pos < patch_len:
        win_ind = patch[pos]
        pos += 1
        has_src = bool(win_ind & VCD_SOURCE)
        has_adler = bool(win_ind & VCD_ADLER32)
        if win_ind & ~(VCD_SOURCE | VCD_ADLER32):
            raise ValueError(f"Unsupported VCDIFF win_indicator: 0x{win_ind:02x}")

        src_seg = b""
        if has_src:
            seg_len, pos = _vcd_decode_varint(patch, pos)
            seg_pos, pos = _vcd_decode_varint(patch, pos)
            if seg_pos + seg_len > len(src):
                raise ValueError("VCDIFF source segment out of bounds")
            src_seg = src[seg_pos : seg_pos + seg_len]

        delta_len, pos = _vcd_decode_varint(patch, pos)
        delta_end = pos + delta_len
        if delta_end > patch_len:
            raise ValueError("VCDIFF delta encoding truncated")

        tgt_win_len, pos = _vcd_decode_varint(patch, pos)
        delta_ind = patch[pos]
        pos += 1
        if delta_ind != 0:
            raise ValueError(f"Unsupported VCDIFF delta_indicator: 0x{delta_ind:02x}")

        data_len, pos = _vcd_decode_varint(patch, pos)
        inst_len, pos = _vcd_decode_varint(patch, pos)
        addr_len, pos = _vcd_decode_varint(patch, pos)

        expected_adler: int | None = None
        if has_adler:
            (expected_adler,) = struct.unpack_from(">I", patch, pos)
            pos += 4

        data_end = pos + data_len
        inst_end = data_end + inst_len
        addr_end = inst_end + addr_len
        if addr_end != delta_end:
            raise ValueError("VCDIFF section lengths do not sum to delta_len")

        data_pos = pos
        inst_pos = data_end
        addr_pos = inst_end
        pos = delta_end

        win_out = bytearray()
        while inst_pos < inst_end:
            op = patch[inst_pos]
            inst_pos += 1
            if op == 1:
                size, inst_pos = _vcd_decode_varint(patch, inst_pos)
                win_out.extend(patch[data_pos : data_pos + size])
                data_pos += size
            elif 2 <= op <= 18:
                size = op - 1
                win_out.extend(patch[data_pos : data_pos + size])
                data_pos += size
            elif op == 19:
                size, inst_pos = _vcd_decode_varint(patch, inst_pos)
                addr, addr_pos = _vcd_decode_varint(patch, addr_pos)
                if addr + size > len(src_seg):
                    raise ValueError("VCDIFF COPY source offset out of bounds")
                win_out.extend(src_seg[addr : addr + size])
            elif 20 <= op <= 34:
                size = op - 16
                addr, addr_pos = _vcd_decode_varint(patch, addr_pos)
                if addr + size > len(src_seg):
                    raise ValueError("VCDIFF COPY source offset out of bounds")
                win_out.extend(src_seg[addr : addr + size])
            else:
                raise ValueError(f"Unsupported VCDIFF instruction opcode: {op}")

        if len(win_out) != tgt_win_len:
            raise ValueError(
                f"VCDIFF window length mismatch: got {len(win_out)}, expected {tgt_win_len}"
            )
        if data_pos != data_end or addr_pos != addr_end:
            raise ValueError("VCDIFF data or address section not fully consumed")

        if expected_adler is not None:
            actual_adler = zlib.adler32(win_out) & 0xFFFFFFFF
            if actual_adler != expected_adler:
                raise ValueError(
                    f"VCDIFF Adler-32 mismatch: got 0x{actual_adler:08x}, expected 0x{expected_adler:08x}"
                )

        out.extend(win_out)

    return bytes(out)


# ---------------------------------------------------------------------------
# BPS1 (Beat Patch System) encoder & decoder
# ---------------------------------------------------------------------------

BPS_SOURCE_READ = 0
BPS_TARGET_READ = 1
BPS_SOURCE_COPY = 2
BPS_TARGET_COPY = 3


def _bps_encode_varint(n: int) -> bytes:
    if n < 0:
        raise ValueError(f"Negative BPS varint: {n}")
    out = bytearray()
    while True:
        x = n & 0x7F
        n >>= 7
        if n == 0:
            out.append(0x80 | x)
            return bytes(out)
        out.append(x)
        n -= 1


def _bps_decode_varint(data: bytes | memoryview, pos: int) -> tuple[int, int]:
    val = 0
    shift = 1
    while True:
        b = data[pos]
        pos += 1
        val += (b & 0x7F) * shift
        if b & 0x80:
            return val, pos
        shift <<= 7
        val += shift


def _iter_bps_ops(src: bytes, tgt: bytes) -> Iterator[PatchOp]:
    """Compute BPS operations across the whole ROM in bounded chunks."""
    src_len = len(src)
    tgt_len = len(tgt)
    src_cursor = 0
    for t_start in range(0, tgt_len, VCDIFF_TARGET_WINDOW):
        t_end = min(tgt_len, t_start + VCDIFF_TARGET_WINDOW)
        t_win = tgt[t_start:t_end]
        s_start = max(0, min(src_cursor, t_start) - VCDIFF_SOURCE_MARGIN)
        s_end = min(src_len, max(src_cursor, t_end) + VCDIFF_SOURCE_MARGIN)
        s_win = src[s_start:s_end]
        ops = _compute_ops(s_win, t_win, src_base=s_start)
        for op in ops:
            yield op
        for op in reversed(ops):
            if op.kind == "copy":
                src_cursor = op.src_off + op.length
                break


def encode_bps(src: bytes, tgt: bytes) -> bytes:
    """Encode `src -> tgt` as a standard BPS1 (Beat Patch System) patch."""
    out = bytearray(b"BPS1")
    out.extend(_bps_encode_varint(len(src)))
    out.extend(_bps_encode_varint(len(tgt)))
    out.extend(_bps_encode_varint(0))  # metadata length = 0

    out_off = 0
    src_rel_off = 0

    for op in _iter_bps_ops(src, tgt):
        if op.kind == "add":
            out.extend(_bps_encode_varint(((op.length - 1) << 2) | BPS_TARGET_READ))
            out.extend(op.data)
            out_off += op.length
        else:
            if op.src_off == out_off:
                out.extend(_bps_encode_varint(((op.length - 1) << 2) | BPS_SOURCE_READ))
            else:
                delta = op.src_off - src_rel_off
                enc = (abs(delta) << 1) | (1 if delta < 0 else 0)
                out.extend(_bps_encode_varint(((op.length - 1) << 2) | BPS_SOURCE_COPY))
                out.extend(_bps_encode_varint(enc))
                src_rel_off = op.src_off + op.length
            out_off += op.length

    src_crc = zlib.crc32(src) & 0xFFFFFFFF
    tgt_crc = zlib.crc32(tgt) & 0xFFFFFFFF
    out.extend(struct.pack("<II", src_crc, tgt_crc))
    patch_crc = zlib.crc32(out) & 0xFFFFFFFF
    out.extend(struct.pack("<I", patch_crc))
    return bytes(out)


def apply_bps(src: bytes, patch: bytes) -> bytes:
    """Apply a standard BPS1 patch, verifying source, target, and patch CRC32 checksums."""
    if len(patch) < 16 or patch[:4] != b"BPS1":
        raise ValueError("Invalid BPS1 header")

    end_actions = len(patch) - 12
    src_crc_exp, tgt_crc_exp, patch_crc_exp = struct.unpack_from("<III", patch, end_actions)
    patch_crc_act = zlib.crc32(patch[:-4]) & 0xFFFFFFFF
    if patch_crc_act != patch_crc_exp:
        raise ValueError(
            f"BPS patch CRC32 mismatch: got 0x{patch_crc_act:08x}, expected 0x{patch_crc_exp:08x}"
        )
    src_crc_act = zlib.crc32(src) & 0xFFFFFFFF
    if src_crc_act != src_crc_exp:
        raise ValueError(
            f"BPS source CRC32 mismatch: got 0x{src_crc_act:08x}, expected 0x{src_crc_exp:08x}"
        )

    pos = 4
    src_size, pos = _bps_decode_varint(patch, pos)
    tgt_size, pos = _bps_decode_varint(patch, pos)
    meta_size, pos = _bps_decode_varint(patch, pos)
    if src_size != len(src):
        raise ValueError(f"BPS source size mismatch: got {len(src)}, expected {src_size}")
    pos += meta_size

    out = bytearray(tgt_size)
    out_off = 0
    src_rel_off = 0
    tgt_rel_off = 0

    while pos < end_actions:
        data, pos = _bps_decode_varint(patch, pos)
        cmd = data & 3
        length = (data >> 2) + 1
        if cmd == BPS_SOURCE_READ:
            out[out_off : out_off + length] = src[out_off : out_off + length]
            out_off += length
        elif cmd == BPS_TARGET_READ:
            out[out_off : out_off + length] = patch[pos : pos + length]
            pos += length
            out_off += length
        elif cmd == BPS_SOURCE_COPY:
            raw, pos = _bps_decode_varint(patch, pos)
            delta = (raw >> 1) * (-1 if (raw & 1) else 1)
            src_rel_off += delta
            out[out_off : out_off + length] = src[src_rel_off : src_rel_off + length]
            src_rel_off += length
            out_off += length
        elif cmd == BPS_TARGET_COPY:
            raw, pos = _bps_decode_varint(patch, pos)
            delta = (raw >> 1) * (-1 if (raw & 1) else 1)
            tgt_rel_off += delta
            for _ in range(length):
                out[out_off] = out[tgt_rel_off]
                out_off += 1
                tgt_rel_off += 1

    if out_off != tgt_size:
        raise ValueError(f"BPS output size mismatch: got {out_off}, expected {tgt_size}")
    tgt_crc_act = zlib.crc32(out) & 0xFFFFFFFF
    if tgt_crc_act != tgt_crc_exp:
        raise ValueError(
            f"BPS target CRC32 mismatch: got 0x{tgt_crc_act:08x}, expected 0x{tgt_crc_exp:08x}"
        )
    return bytes(out)
