"""Ace Attorney DS and HD .mdt script parser and serializer.

Opcode argument counts (0x00..0x7F) are derived from MessageSystem.CodeProc_*
IL in HD Trilogy's Assembly-CSharp.dll and from the handlers in the DS ROMs.
The second game (JFA, GS2) differs in three opcodes, see arg_counts().
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Union

# Number of u16 argument words consumed by each control opcode (0x00..0x7F).
OPCODE_ARG_COUNTS: dict[int, int] = {
    0x00: 0, 0x01: 0, 0x02: 0, 0x03: 1, 0x04: 1, 0x05: 2, 0x06: 2, 0x07: 0,
    0x08: 2, 0x09: 3, 0x0A: 1, 0x0B: 1, 0x0C: 1, 0x0D: 0, 0x0E: 1, 0x0F: 2,
    0x10: 1, 0x11: 0, 0x12: 3, 0x13: 1, 0x14: 0, 0x15: 0, 0x16: 0, 0x17: 1,
    0x18: 1, 0x19: 2, 0x1A: 4, 0x1B: 1, 0x1C: 1, 0x1D: 1, 0x1E: 3, 0x1F: 0,
    0x20: 1, 0x21: 0, 0x22: 2, 0x23: 2, 0x24: 0, 0x25: 1, 0x26: 1, 0x27: 2,
    0x28: 1, 0x29: 1, 0x2A: 3, 0x2B: 0, 0x2C: 1, 0x2D: 0, 0x2E: 0, 0x2F: 2,
    0x30: 1, 0x31: 2, 0x32: 2, 0x33: 5, 0x34: 1, 0x35: 2, 0x36: 1, 0x37: 2,
    0x38: 1, 0x39: 1, 0x3A: 3, 0x3B: 2, 0x3C: 1, 0x3D: 1, 0x3E: 1, 0x3F: 0,
    0x40: 0, 0x41: 0, 0x42: 1, 0x43: 1, 0x44: 1, 0x45: 0, 0x46: 1, 0x47: 2,
    0x48: 2, 0x49: 0, 0x4A: 1, 0x4B: 2, 0x4C: 0, 0x4D: 2, 0x4E: 1, 0x4F: 7,
    0x50: 1, 0x51: 2, 0x52: 1, 0x53: 0, 0x54: 2, 0x55: 2, 0x56: 0, 0x57: 1,
    0x58: 0, 0x59: 1, 0x5A: 1, 0x5B: 2, 0x5C: 3, 0x5D: 1, 0x5E: 1, 0x5F: 3,
    0x60: 4, 0x61: 3, 0x62: 0, 0x63: 0, 0x64: 1, 0x65: 2, 0x66: 3, 0x67: 0,
    0x68: 0, 0x69: 2, 0x6A: 1, 0x6B: 3, 0x6C: 1, 0x6D: 1, 0x6E: 1, 0x6F: 1,
    0x70: 0, 0x71: 3, 0x72: 0, 0x73: 0, 0x74: 2, 0x75: 4, 0x76: 2, 0x77: 2,
    0x78: 1, 0x79: 0, 0x7A: 1, 0x7B: 2, 0x7C: 0, 0x7D: 0, 0x7E: 0, 0x7F: 0,
}

# Opcodes that take a different number of arguments in the second game, on DS and in HD.
_JFA_ARG_COUNTS: dict[int, int] = {0x6C: 0, 0x7D: 1, 0x7E: 1}


def arg_counts(game: str | None = None) -> dict[int, int]:
    """Return the argument counts for a game: AA1, JFA, T&T, or GS1, GS2, GS3."""
    return OPCODE_ARG_COUNTS | _JFA_ARG_COUNTS if game in ("JFA", "GS2") else OPCODE_ARG_COUNTS


# Human-readable names for the most common control codes.
OPCODE_NAMES: dict[int, str] = {
    0x00: "init",
    0x01: "newline",
    0x02: "next_page",
    0x03: "color",
    0x04: "pause_flag",
    0x05: "bgm",
    0x06: "se",
    0x08: "choice_2",
    0x09: "choice_3",
    0x0B: "speed",
    0x0C: "wait",
    0x0D: "end_msg",
    0x0E: "speaker",
    0x0F: "testimony_anim",
    0x12: "fade",
    0x13: "item_icon",
    0x14: "item_clear",
    0x15: "objection_mark",
    0x19: "bg",
    0x1B: "bg_change",
    0x1C: "text_mode",
    0x1E: "char_anim",
    0x1F: "clear_char",
    0x27: "shake",
    0x2C: "jump",
    0x2D: "clear_wait",
    0x2E: "next_page_noclear",
    0x2F: "anim",
    0x35: "jump_if",
}

@dataclass(frozen=True)
class ControlToken:
    """Control opcode (< 0x80) with its u16 arguments."""

    opcode: int
    args: tuple[int, ...] = ()

    @property
    def name(self) -> str:
        return OPCODE_NAMES.get(self.opcode, f"op_{self.opcode:02x}")

    def encode(self) -> bytes:
        words = (self.opcode, *self.args)
        return struct.pack(f"<{len(words)}H", *words)


@dataclass(frozen=True)
class TextToken:
    """Character glyph token (>= 0x80)."""

    code: int

    def encode(self) -> bytes:
        return struct.pack("<H", self.code)


Token = Union[ControlToken, TextToken]


@dataclass
class MessageSegment:
    """One contiguous byte segment in an .mdt body, keyed by its starting offset."""

    offset: int
    tokens: list[Token] = field(default_factory=list)
    raw_remainder: bytes = b""

    def encode(self) -> bytes:
        parts = [tok.encode() for tok in self.tokens]
        if self.raw_remainder:
            parts.append(self.raw_remainder)
        return b"".join(parts)


@dataclass
class MDTFile:
    """Parsed .mdt script file preserving full header table and body fidelity."""

    offsets: list[int]
    segments: list[MessageSegment]
    preamble: bytes = b""
    trailer: bytes = b""

    @property
    def n_msg(self) -> int:
        return len(self.offsets)

    def get_segment_by_msg_index(self, msg_index: int) -> MessageSegment | None:
        """Return the segment corresponding to message index, or None if OOB/stub."""
        off = self.offsets[msg_index]
        for seg in self.segments:
            if seg.offset == off:
                return seg
        return None

    def get_tokens(self, msg_index: int) -> list[Token]:
        """Return parsed tokens for message index (empty list if stub/OOB)."""
        seg = self.get_segment_by_msg_index(msg_index)
        return seg.tokens if seg is not None else []


def parse_tokens(data: bytes | bytearray | memoryview, game: str | None = None) -> tuple[list[Token], bytes]:
    """Parse a byte slice of 16-bit LE words into tokens.

    Returns (tokens, raw_remainder) where raw_remainder holds any trailing
    bytes that could not form a complete instruction (e.g. odd byte or a
    truncated opcode caused by an upstream misaligned offset).
    """
    counts = arg_counts(game)
    buf = bytes(data)
    tokens: list[Token] = []
    pos = 0
    end = len(buf)

    while pos + 2 <= end:
        (word,) = struct.unpack_from("<H", buf, pos)
        if word < 0x80:
            nargs = counts.get(word)
            if nargs is None:
                return tokens, buf[pos:]
            needed = 2 + nargs * 2
            if pos + needed > end:
                return tokens, buf[pos:]
            args = (
                struct.unpack_from(f"<{nargs}H", buf, pos + 2) if nargs else ()
            )
            tokens.append(ControlToken(word, args))
            pos += needed
        else:
            tokens.append(TextToken(word))
            pos += 2

    return tokens, buf[pos:]


def parse(data: bytes | bytearray | memoryview, game: str | None = None) -> MDTFile:
    """Parse a raw (decompressed/decrypted) .mdt buffer. `game` selects the argument counts."""
    buf = bytes(data)
    if len(buf) < 4:
        raise ValueError(f"MDT buffer too short: {len(buf)} bytes")
    (n_msg,) = struct.unpack_from("<I", buf, 0)
    hdr_end = 4 + n_msg * 4
    if hdr_end > len(buf):
        raise ValueError(
            f"MDT header exceeds buffer: n_msg={n_msg} needs {hdr_end}, got {len(buf)}"
        )

    offsets = list(struct.unpack_from(f"<{n_msg}I", buf, 4)) if n_msg else []
    valid = sorted(set(o for o in offsets if hdr_end <= o <= len(buf)))

    preamble = b""
    segments: list[MessageSegment] = []

    if not valid:
        trailer = buf[hdr_end:]
        return MDTFile(offsets=offsets, segments=[], preamble=b"", trailer=trailer)

    if valid[0] > hdr_end:
        preamble = buf[hdr_end : valid[0]]

    for i, start in enumerate(valid):
        end = valid[i + 1] if i + 1 < len(valid) else len(buf)
        tokens, remainder = parse_tokens(buf[start:end], game)
        segments.append(MessageSegment(offset=start, tokens=tokens, raw_remainder=remainder))

    return MDTFile(offsets=offsets, segments=segments, preamble=preamble, trailer=b"")


def encode(mdt: MDTFile, *, recompute_offsets: bool = True) -> bytes:
    """Serialize an MDTFile back to bytes.

    When `recompute_offsets` is True (default), each segment is placed
    sequentially after the header (and any preamble), and all header table
    entries pointing to parsed segments are remapped to the new offsets while
    out-of-bounds/stub table entries (e.g. 0x00540002) are preserved verbatim.
    """
    n_msg = len(mdt.offsets)
    hdr_end = 4 + n_msg * 4
    body = bytearray(mdt.preamble)
    remap: dict[int, int] = {}

    for seg in mdt.segments:
        new_off = hdr_end + len(body)
        remap[seg.offset] = new_off
        body.extend(seg.encode())

    if mdt.trailer:
        body.extend(mdt.trailer)

    if recompute_offsets:
        new_offsets = [remap.get(off, off) for off in mdt.offsets]
    else:
        new_offsets = list(mdt.offsets)

    header = bytearray(hdr_end)
    struct.pack_into("<I", header, 0, n_msg)
    if n_msg:
        struct.pack_into(f"<{n_msg}I", header, 4, *new_offsets)

    return bytes(header) + bytes(body)
