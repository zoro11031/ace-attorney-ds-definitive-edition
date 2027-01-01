"""Nintendo DS LZ10 (0x10) compression and decompression."""

from __future__ import annotations

import struct
from collections import deque

_MAGIC = 0x10
_MAX_WINDOW = 0x1000
_MIN_MATCH = 3
_MAX_MATCH = 18
_MAX_RAW_SIZE = 0xFFFFFF


def pad_to_4(data: bytes) -> bytes:
    """Pad bytes with NUL bytes to a 4-byte boundary."""
    rem = len(data) & 3
    if rem == 0:
        return data
    return data + b"\x00" * (4 - rem)


def decompress(data: bytes | bytearray | memoryview) -> bytes:
    """Decompress a Nintendo DS LZ10-compressed buffer."""
    buf = bytes(data)
    if len(buf) < 4:
        raise ValueError(f"LZ10 buffer too short: {len(buf)} bytes")
    header = int.from_bytes(buf[:4], "little")
    if (header & 0xFF) != _MAGIC:
        raise ValueError(f"Invalid LZ10 magic byte: 0x{header & 0xFF:02x}")
    out_len = header >> 8
    out = bytearray(out_len)
    src = 4
    dst = 0
    src_len = len(buf)

    while dst < out_len:
        if src >= src_len:
            raise ValueError(
                f"Truncated LZ10 stream: expected {out_len} output bytes, got {dst}"
            )
        flags = buf[src]
        src += 1
        for bit in range(8):
            if dst >= out_len:
                break
            if flags & (0x80 >> bit):
                if src + 1 >= src_len:
                    raise ValueError(
                        f"Truncated LZ10 backreference at offset {src} (dst={dst}/{out_len})"
                    )
                b1 = buf[src]
                b2 = buf[src + 1]
                src += 2
                length = (b1 >> 4) + _MIN_MATCH
                disp = ((b1 & 0x0F) << 8) | b2
                ref = dst - disp - 1
                if ref < 0:
                    raise ValueError(
                        f"Invalid LZ10 backreference disp={disp + 1} at dst={dst}"
                    )
                if dst + length > out_len:
                    length = out_len - dst
                for _ in range(length):
                    out[dst] = out[ref]
                    dst += 1
                    ref += 1
            else:
                if src >= src_len:
                    raise ValueError(
                        f"Truncated LZ10 literal at offset {src} (dst={dst}/{out_len})"
                    )
                out[dst] = buf[src]
                src += 1
                dst += 1

    return bytes(out)


def compress(data: bytes | bytearray | memoryview, *, pad4: bool = False) -> bytes:
    """Compress bytes using Nintendo DS LZ10 format.

    Uses a 3-byte rolling hash index over the 4096-byte sliding window for
    fast compression while remaining strictly compatible with DS BIOS LZ77UnComp.
    """
    src = bytes(data)
    n = len(src)
    if n > _MAX_RAW_SIZE:
        raise ValueError(f"Input too large for LZ10: {n} bytes (max {_MAX_RAW_SIZE})")

    out = bytearray(4)
    out[0] = _MAGIC
    out[1] = n & 0xFF
    out[2] = (n >> 8) & 0xFF
    out[3] = (n >> 16) & 0xFF

    # Map 3-byte trigram -> deque of recent starting offsets (newest on right)
    index: dict[bytes, deque[int]] = {}
    pos = 0

    def _add_pos(p: int) -> None:
        if p + _MIN_MATCH <= n:
            key = src[p : p + 3]
            bucket = index.get(key)
            if bucket is None:
                index[key] = deque([p], maxlen=64)
            else:
                bucket.append(p)

    while pos < n:
        flag_pos = len(out)
        out.append(0)
        flags = 0

        for bit in range(8):
            if pos >= n:
                break

            best_len = 0
            best_disp = 0
            if pos + _MIN_MATCH <= n:
                key = src[pos : pos + 3]
                bucket = index.get(key)
                if bucket:
                    min_cand = pos - _MAX_WINDOW
                    if min_cand < 0:
                        min_cand = 0
                    max_len = min(_MAX_MATCH, n - pos)
                    # Iterate from most recent to oldest candidate for better locality
                    for cand in reversed(bucket):
                        if cand < min_cand:
                            break
                        if src[cand + best_len] != src[pos + best_len]:
                            continue
                        length = 0
                        while length < max_len and src[cand + length] == src[pos + length]:
                            length += 1
                        if length >= _MIN_MATCH and length > best_len:
                            best_len = length
                            best_disp = pos - cand
                            if best_len == max_len:
                                break

            if best_len >= _MIN_MATCH:
                flags |= 0x80 >> bit
                disp_m1 = best_disp - 1
                out.append(((best_len - _MIN_MATCH) << 4) | (disp_m1 >> 8))
                out.append(disp_m1 & 0xFF)
                for p in range(pos, pos + best_len):
                    _add_pos(p)
                pos += best_len
            else:
                out.append(src[pos])
                _add_pos(pos)
                pos += 1

        out[flag_pos] = flags

    result = bytes(out)
    return pad_to_4(result) if pad4 else result


Token = tuple[int, int]  # (length, displacement), or (1, byte) for a literal


def _longest_matches(data: bytes, start: int, end: int) -> list[Token]:
    """Return the longest (length, displacement) for each position in [start, end)."""
    out = []
    for pos in range(start, end):
        length, found = _MIN_MATCH, 0
        while length <= min(_MAX_MATCH, end - pos):
            # Displacement 1 is left out: the BIOS cannot use it when writing to VRAM.
            at = data.rfind(data[pos : pos + length], max(0, pos - _MAX_WINDOW), max(0, pos + length - 2))
            if at < 0:
                break
            found, length = pos - at, length + 1
        out.append((length - 1, found) if found else (0, 0))
    return out


def _encode_tokens(size: int, tokens: list[Token]) -> bytes:
    out = bytearray(struct.pack("<I", size << 8 | _MAGIC))
    for i in range(0, len(tokens), 8):
        flags, body = 0, bytearray()
        for bit, (length, value) in enumerate(tokens[i : i + 8]):
            if length == 1:
                body.append(value)
            else:
                flags |= 0x80 >> bit
                body += struct.pack(">H", (length - _MIN_MATCH) << 12 | value - 1)
        out.append(flags)
        out += body
    return bytes(out)


def _decode_tokens(stream: bytes) -> list[Token]:
    size = struct.unpack_from("<I", stream)[0] >> 8
    tokens: list[Token] = []
    at, done = 4, 0
    while done < size:
        flags = stream[at]
        at += 1
        for bit in range(8):
            if done >= size:
                break
            if flags & 0x80 >> bit:
                word = stream[at] << 8 | stream[at + 1]
                token = ((word >> 12) + _MIN_MATCH, (word & 0xFFF) + 1)
                at += 2
            else:
                token = (1, stream[at])
                at += 1
            tokens.append(token)
            done += token[0]
    return tokens


def _best_tokens(data: bytes, start: int, end: int, count_mod_8: int | None) -> list[Token] | None:
    """Encode data[start:end] in the fewest bits, with a token count that is fixed modulo 8."""
    match = _longest_matches(data, start, end)
    n, never = end - start, 1 << 30
    phases = 1 if count_mod_8 is None else 8
    # cost[p][k]: fewest bits for the rest from p, using k tokens modulo `phases`.
    cost = [[never] * phases for _ in range(n + 1)]
    step = [[1] * phases for _ in range(n)]
    cost[n][0] = 0
    for p in range(n - 1, -1, -1):
        here = cost[p]
        for k in range(phases):
            here[k] = 9 + cost[p + 1][k - 1]
        for length in range(_MIN_MATCH, match[p][0] + 1):
            rest = cost[p + length]
            for k in range(phases):
                if 17 + rest[k - 1] < here[k]:
                    here[k], step[p][k] = 17 + rest[k - 1], length
    k = count_mod_8 or 0
    if cost[0][k] >= never:
        return None
    tokens, p = [], 0
    while p < n:
        length = step[p][k]
        tokens.append((1, data[start + p]) if length == 1 else (length, match[p][1]))
        p, k = p + length, (k - 1) % phases
    return tokens


def compress_optimal(data: bytes) -> bytes:
    """Compress to the smallest LZ10 size. Slow, so use it for data of a few KB."""
    return _encode_tokens(len(data), _best_tokens(data, 0, len(data), None) or [])


def recompress(stream: bytes, data: bytes) -> bytes:
    """Compress `data`, an edited copy of the contents of `stream`.

    The result repeats long runs of `stream` for the text that did not change, even
    where it moved, so a patch between the two holds little more than the edits.
    """
    old = _decode_tokens(stream)
    old_data = decompress(stream)
    starts, pos = [], 0
    for length, _ in old:
        starts.append(pos)
        pos += length
    key_size, min_run = 16, 24
    by_key: dict[bytes, list[int]] = {}
    for i, at in enumerate(starts):
        by_key.setdefault(old_data[at : at + key_size], []).append(i)

    def run_from(i: int, at: int, limit: int) -> int:
        """Count the old tokens from `i` that reproduce data[at:], up to `limit`."""
        count = 0
        while count < limit and i < len(old):
            length, value = old[i]
            if at + length > len(data):
                break
            if length == 1:
                if data[at] != value:
                    break
            elif value > at or any(data[at + k] != data[at + k - value] for k in range(length)):
                break
            at, i, count = at + length, i + 1, count + 1
        return count

    out: list[Token] = []
    pos = i = 0
    while pos < len(data):
        count = run_from(i, pos, len(old))
        out += old[i : i + count]
        pos += sum(length for length, _ in old[i : i + count])
        i += count
        # Encode new tokens up to the next place where a run of old tokens fits.
        tokens = None
        for end in range(pos, len(data)):
            nearest = sorted(by_key.get(data[end : end + key_size], ()), key=lambda j: abs(j - i))[:8]
            j = next((j for j in nearest if run_from(j, end, min_run) == min_run), None)
            if j is None:
                continue
            # Flag bytes cover 8 tokens, so the run must start at the same place in one.
            tokens = _best_tokens(data, pos, end, (j - len(out)) % 8)
            if tokens is not None:
                out += tokens
                pos, i = end, j
                break
        if tokens is None:
            out += _best_tokens(data, pos, len(data), None) or []
            break
    return _encode_tokens(len(data), out)
