"""Reverse-engineered data.bin graphic-text utilities for USA Ace Attorney DS ROMs.

Supports AGYE (AA1), A2GE (JFA), and YG3E (T&T):
- Nintendo DS BIOS RLE (0x30) decompress / compress
- Self-describing <u32 count> + <u32 off, u32 size> sub-archive unpack / repack
- Linear 4bpp (cho: 256x32, ba/sel: 128x32) and tiled 4bpp (note: 128x64,
  nolb: 128x16) encoders / decoders
- HD Trilogy auxiliary table loader (*_u.bin, *_u.cho)
- Label renderer and patcher: `patch_data_bin(data_bin, game_code, revisions)`
"""

from __future__ import annotations

import re
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import charmap
import crypto
import lz10

# Default HD Trilogy scenario root relative to the workspace root.
_DEFAULT_HD_ROOT = (
    Path(__file__).resolve().parent.parent
    / "Phoenix Wright Ace Attorney Trilogy"
    / "PWAAT_Data"
    / "StreamingAssets"
)


@dataclass(frozen=True)
class SubArchiveTable:
    """Descriptor for a <u32 count> + <u32 off, u32 size> LZ10 sub-archive."""

    name: str
    offset: int
    count: int
    kind: str  # "note", "nolb", "cho"


@dataclass(frozen=True)
class FixedArrayTable:
    """Descriptor for a fixed-stride uncompressed 0x020403 graphic array."""

    name: str
    offset: int
    count: int
    stride: int  # 0x8B4 bytes
    width: int   # 128
    height: int  # 32
    kind: str  # "ba", "sel"


@dataclass(frozen=True)
class GameGfxSpec:
    """Complete data.bin graphic-text offset map for one USA DS ROM."""

    game_code: str
    hd_dir: str      # "GS1", "GS2", "GS3"
    hd_prefix: str   # "gs1", "gs2", "gs3"
    note_en: SubArchiveTable
    nolb_en: SubArchiveTable
    cho_en: SubArchiveTable
    ba_en: FixedArrayTable
    sel_en: FixedArrayTable


GFX_SPECS: dict[str, GameGfxSpec] = {
    "AGYE": GameGfxSpec(
        game_code="AGYE",
        hd_dir="GS1",
        hd_prefix="gs1",
        note_en=SubArchiveTable(
            name="note_en", offset=0x1AE2EA4, count=177,
            kind="note",
        ),
        nolb_en=SubArchiveTable(
            name="nolb_en", offset=0x1B14878, count=143,
            kind="nolb",
        ),
        cho_en=SubArchiveTable(
            name="cho_en", offset=0x263BF4C, count=351,
            kind="cho",
        ),
        ba_en=FixedArrayTable(
            name="ba_en", offset=0x26B1778, count=28,
            stride=0x8B4, width=128, height=32, kind="ba",
        ),
        sel_en=FixedArrayTable(
            name="sel_en", offset=0x2726F58, count=188,
            stride=0x8B4, width=128, height=32, kind="sel",
        ),
    ),
    "A2GE": GameGfxSpec(
        game_code="A2GE",
        hd_dir="GS2",
        hd_prefix="gs2",
        note_en=SubArchiveTable(
            name="note_en", offset=0x0057A48, count=156,
            kind="note",
        ),
        nolb_en=SubArchiveTable(
            name="nolb_en", offset=0x007FDD0, count=122,
            kind="nolb",
        ),
        cho_en=SubArchiveTable(
            name="cho_en", offset=0x090C180, count=239,
            kind="cho",
        ),
        ba_en=FixedArrayTable(
            name="ba_en", offset=0x0963890, count=26,
            stride=0x8B4, width=128, height=32, kind="ba",
        ),
        sel_en=FixedArrayTable(
            name="sel_en", offset=0x09BE5FC, count=141,
            stride=0x8B4, width=128, height=32, kind="sel",
        ),
    ),
    "YG3E": GameGfxSpec(
        game_code="YG3E",
        hd_dir="GS3",
        hd_prefix="gs3",
        note_en=SubArchiveTable(
            name="note_en", offset=0x0D18E28, count=212,
            kind="note",
        ),
        nolb_en=SubArchiveTable(
            name="nolb_en", offset=0x0D106F0, count=144,
            kind="nolb",
        ),
        cho_en=SubArchiveTable(
            name="cho_en", offset=0x08C1460, count=210,
            kind="cho",
        ),
        ba_en=FixedArrayTable(
            name="ba_en", offset=0x090EBEC, count=22,
            stride=0x8B4, width=128, height=32, kind="ba",
        ),
        sel_en=FixedArrayTable(
            name="sel_en", offset=0x0960564, count=128,
            stride=0x8B4, width=128, height=32, kind="sel",
        ),
    ),
}

# ---------------------------------------------------------------------------
# Sub-archive (<u32 count> + <u32 rel_off, u32 size>) unpack / repack
# ---------------------------------------------------------------------------

def _align_up(value: int, alignment: int) -> int:
    rem = value % alignment
    return value if rem == 0 else value + (alignment - rem)


def unpack_sub_archive(data: bytes | bytearray, offset: int = 0) -> tuple[list[bytes], int]:
    """Unpack a self-describing sub-archive starting at `offset`.

    Returns `(raw_entries, total_span_bytes)` where `total_span_bytes` spans
    from `offset` to the end of the last entry (unaligned).
    """
    buf = bytes(data)
    if offset + 4 > len(buf):
        raise ValueError(f"Sub-archive header truncated at 0x{offset:x}")
    (count,) = struct.unpack_from("<I", buf, offset)
    hdr_end = 4 + count * 8
    if offset + hdr_end > len(buf):
        raise ValueError(
            f"Sub-archive entry table truncated at 0x{offset:x} (count={count})"
        )
    entries: list[bytes] = []
    max_end = hdr_end
    for i in range(count):
        rel_off, size = struct.unpack_from("<2I", buf, offset + 4 + i * 8)
        abs_start = offset + rel_off
        abs_end = abs_start + size
        if abs_end > len(buf):
            raise ValueError(
                f"Sub-archive entry {i} out of bounds at 0x{abs_start:x}+0x{size:x}"
            )
        entries.append(buf[abs_start:abs_end])
        if rel_off + size > max_end:
            max_end = rel_off + size
    return entries, max_end


def pack_sub_archive(
    entries: list[bytes],
    *,
    align: int = 4,
    pad_to_size: int | None = None,
) -> bytes:
    """Pack raw entries into a <u32 count> + <u32 rel_off, u32 size> archive."""
    count = len(entries)
    out = bytearray(4 + count * 8)
    struct.pack_into("<I", out, 0, count)
    for i, entry in enumerate(entries):
        if align > 1:
            pad_to = _align_up(len(out), align)
            if pad_to > len(out):
                out.extend(b"\x00" * (pad_to - len(out)))
        rel_off = len(out)
        out.extend(entry)
        struct.pack_into("<2I", out, 4 + i * 8, rel_off, len(entry))
    if pad_to_size is not None:
        if len(out) > pad_to_size:
            raise ValueError(
                f"Repacked sub-archive ({len(out)} bytes) exceeds fixed slot "
                f"({pad_to_size} bytes)"
            )
        if len(out) < pad_to_size:
            out.extend(b"\x00" * (pad_to_size - len(out)))
    return bytes(out)


# ---------------------------------------------------------------------------
# Color & pixel codecs (4bpp linear + 4bpp 8x8 tiled)
# ---------------------------------------------------------------------------

def decode_linear_4bpp(buf: bytes | bytearray, offset: int, width: int, height: int) -> list[list[int]]:
    """Decode a linear 4bpp bitmap (low nibble first) into a 2D index grid."""
    stride = width // 2
    rows: list[list[int]] = []
    for y in range(height):
        row = [0] * width
        base = offset + y * stride
        for x in range(0, width, 2):
            b = buf[base + (x // 2)]
            row[x] = b & 0x0F
            row[x + 1] = (b >> 4) & 0x0F
        rows.append(row)
    return rows


def encode_linear_4bpp(grid: list[list[int]]) -> bytes:
    """Encode a 2D 4-bit palette index grid into linear 4bpp bytes."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    if width & 1:
        raise ValueError(f"Linear 4bpp width must be even, got {width}")
    out = bytearray(height * (width // 2))
    pos = 0
    for row in grid:
        for x in range(0, width, 2):
            out[pos] = (row[x] & 0x0F) | ((row[x + 1] & 0x0F) << 4)
            pos += 1
    return bytes(out)


def decode_note_128x64(raw: bytes | bytearray) -> list[list[int]]:
    """Decode a 0x1000-byte Court Record `note` graphic (two 64x64 8x8-tile halves)."""
    grid = [[0] * 128 for _ in range(64)]
    for side_idx, side_off in enumerate((0, 0x800)):
        x_base = side_idx * 64
        for ty in range(8):
            for tx in range(8):
                base = side_off + (ty * 8 + tx) * 32
                for py in range(8):
                    y = ty * 8 + py
                    for px in range(0, 8, 2):
                        b = raw[base + py * 4 + (px // 2)]
                        grid[y][x_base + tx * 8 + px] = b & 0x0F
                        grid[y][x_base + tx * 8 + px + 1] = (b >> 4) & 0x0F
    return grid


def encode_note_128x64(grid: list[list[int]]) -> bytes:
    """Encode a 128x64 4-bit index grid into a 0x1000-byte `note` tile buffer."""
    out = bytearray(0x1000)
    for side_idx, side_off in enumerate((0, 0x800)):
        x_base = side_idx * 64
        for ty in range(8):
            for tx in range(8):
                base = side_off + (ty * 8 + tx) * 32
                for py in range(8):
                    y = ty * 8 + py
                    for px in range(0, 8, 2):
                        lo = grid[y][x_base + tx * 8 + px] & 0x0F
                        hi = grid[y][x_base + tx * 8 + px + 1] & 0x0F
                        out[base + py * 4 + (px // 2)] = lo | (hi << 4)
    return bytes(out)


def decode_button_bundle(raw: bytes | bytearray, width: int, height: int) -> tuple[bytes, list[list[int]], bytes]:
    """Split a 0x020503 (cho, 256x32) or 0x020403 (ba/sel, 128x32) bundle.

    Returns `(header_20b, pixel_grid, palette_tail_160b)`.
    """
    hdr = bytes(raw[:0x14])
    px_len = (width * height) // 2
    grid = decode_linear_4bpp(raw, 0x14, width, height)
    pal_tail = bytes(raw[0x14 + px_len :])
    return hdr, grid, pal_tail


def encode_button_bundle(hdr: bytes, grid: list[list[int]], pal_tail: bytes) -> bytes:
    """Reassemble a button graphic bundle preserving exact header and palettes."""
    return hdr + encode_linear_4bpp(grid) + pal_tail


# ---------------------------------------------------------------------------
# DS bitmap font extractor & text-to-button renderer
# ---------------------------------------------------------------------------

def _normalize_hd_text(text: str) -> str:
    """Convert HD Trilogy fullwidth Unicode text to ASCII/DS-compatible text."""
    out: list[str] = []
    for ch in text:
        cp = ord(ch)
        if cp == 0x3000:
            out.append(" ")
        elif 0xFF01 <= cp <= 0xFF5E:
            out.append(chr(cp - 0xFEE0))
        elif ch in ("\u2018", "\u2019"):
            out.append("'")
        elif ch in ("\u201C", "\u201D"):
            out.append('"')
        elif ch in ("\u2013", "\u2014", "\u2015"):
            out.append("-")
        elif ch == "\u2026":
            out.append("...")
        else:
            out.append(ch)
    return "".join(out)


def load_hd_aux_table(path: str | Path) -> dict[int, str]:
    """Decrypt and parse an HD Trilogy *_u.bin / *_u.cho auxiliary text table."""
    raw = crypto.decrypt_file(path)
    records: dict[int, str] = {}
    pos = 0
    while pos + 2 <= len(raw):
        (idx,) = struct.unpack_from("<H", raw, pos)
        pos += 2
        chars: list[str] = []
        while pos + 2 <= len(raw):
            (ch,) = struct.unpack_from("<H", raw, pos)
            pos += 2
            if ch == 0:
                break
            chars.append(chr(ch))
        records[idx] = _normalize_hd_text("".join(chars)).strip()
    return records


# ---------------------------------------------------------------------------
# Label rendering
# ---------------------------------------------------------------------------

LABEL_FONT = "/usr/share/fonts/gsfonts/NimbusSans-Regular.otf"
_OVERSAMPLE = 8
_FACE = 2  # palette index of a button face; 4..15 blend from the face to the ink


def render_button_text(grid: list[list[int]], text: str, margin: int, border: int, size: int) -> list[list[int]]:
    """Return a button image with its text replaced.

    The size and position reproduce the original images. Text that is wider than
    the button without `margin` is squeezed to fit, as in the originals. The old
    text is cleared up to `border` pixels from the image edge. Needs Pillow and Nimbus Sans.
    """
    from PIL import Image, ImageDraw, ImageFont

    width, top, bottom, n = len(grid[0]), 5, 27, _OVERSAMPLE
    text = text.replace("'", "\u2019")
    font = ImageFont.truetype(LABEL_FONT, size * n, layout_engine=ImageFont.Layout.BASIC)
    length = font.getlength(text)
    drawn = min(length, (width - 2 * margin) * n)
    line = Image.new("L", (round(length), 32 * n), 0)
    ImageDraw.Draw(line).text((0, 22 * n), text, fill=255, font=font, anchor="ls")
    image = Image.new("L", (width * n, 32 * n), 0)
    image.paste(line.resize((round(drawn), 32 * n), Image.BILINEAR), (round((width * n - drawn) / 2), 0))
    coverage = image.resize((width, 32), Image.BOX).load()

    out = [row[:] for row in grid]
    for y in range(top, bottom):
        for x in range(border, width - border):
            ink = round(coverage[x, y] * 12 / 255)
            if ink or grid[y][x] >= 4:
                out[y][x] = 3 + ink if ink else _FACE
    return out


# A name label is 128x16 pixels of 1-bit text: index 1 is the background, 2 the ink.
_NAME_W, _NAME_H = 128, 16


def _name_offset(x: int, y: int) -> int:
    tile = x // 32 * 8 + y // 8 * 4 + x // 8 % 4
    return tile * 32 + y % 8 * 4 + x % 8 // 2


def decode_name(raw: bytes) -> list[int]:
    """Return the label as 128 columns, each a bit mask of inked rows."""
    ink = lambda x, y: (raw[_name_offset(x, y)] >> (4 * (x & 1))) & 15 > 1
    return [sum(ink(x, y) << y for y in range(_NAME_H)) for x in range(_NAME_W)]


def _runs(columns: list[int]) -> list[tuple[int, int]]:
    """Return (start, end) of each group of inked columns."""
    runs, start = [], None
    for x, column in enumerate([*columns, 0]):
        if column and start is None:
            start = x
        elif not column and start is not None:
            runs.append((start, x))
            start = None
    return runs


def harvest_name_font(names: list[bytes], texts: dict[int, str]) -> dict[str, list[int]]:
    """Cut letters out of the labels whose text is known.

    A label is used only when its number of separate shapes matches its text, and
    the most frequent shape of each letter is kept.
    """
    seen: dict[str, dict[tuple[int, ...], int]] = {}
    for index, text in texts.items():
        letters = text.replace(" ", "")
        columns = decode_name(names[index]) if index < len(names) else []
        runs = _runs(columns)
        if not letters.isascii() or '"' in letters or len(runs) != len(letters):
            continue
        for letter, (a, b) in zip(letters, runs):
            shapes = seen.setdefault(letter, {})
            shape = tuple(columns[a:b])
            shapes[shape] = shapes.get(shape, 0) + 1
    return {letter: list(max(shapes, key=shapes.get)) for letter, shapes in seen.items()}


def render_name(text: str, font: dict[str, list[int]]) -> bytes:
    """Draw a Court Record name with letters from harvest_name_font()."""
    shapes = [list(font[ch]) if ch != " " else [0, 0] for ch in text]
    size = lambda: sum(map(len, shapes)) + len(shapes) - 1
    while size() > _NAME_W:
        # Narrow the widest letter that has two equal adjacent columns.
        fits = [(len(s), k, i) for k, s in enumerate(shapes) for i in range(len(s) - 1) if s[i] == s[i + 1] != 0]
        if not fits:
            raise ValueError(f"name does not fit: {text!r}")
        _, k, i = max(fits)
        del shapes[k][i]
    columns: list[int] = []
    for shape in shapes:
        columns += [*shape, 0]
    left = (_NAME_W - size()) // 2
    out = bytearray(b"\x11" * 0x400)
    for x, column in enumerate(columns, left):
        for y in range(_NAME_H):
            if column >> y & 1:
                out[_name_offset(x, y)] += 0x10 if x & 1 else 0x01
    return bytes(out)


# Facts ("Type: Evidence") are 128x64 images with three lines, 15 pixels apart.
# Ink is index 2. Index 14 is a shadow one pixel below the ink, 15 the background.
_FACT_INK, _FACT_SHADOW, _FACT_PAPER = 2, 14, 15
_FACT_TOP, _FACT_PITCH = 3, 15
# Entries with known text that supply the letters.
_FACT_SAMPLES = {
    "AGYE": {
        51: ["Type:Other", "Retrieved from the", "Staff Room."],
        52: ["Type:Photographs", "Retrieved at the front", "entrance of the Studio."],
        55: ["Type:Weapons", "Submitted as evidence", "by Detective Gumshoe."],
        59: ["Type:Documents", "Received from Dee", "Vasquez."],
        61: ["Type:Other", "Retrieved in front of", "Studio One."],
        144: ["Type:Evidence", "Submitted as evidence", "during the trial."],
        165: ["Type:Photographs", "Retrieved from the", "Chief's Office."],
    },
    "A2GE": {
        72: ["Type: Evidence", "Received from", "Detective Gumshoe."],
        80: ["Type: Evidence", "Submitted as evidence", "by Detective Gumshoe."],
    },
}


def _fact_columns(grid: list[list[int]], row: int) -> list[int]:
    top = _FACT_TOP + row * _FACT_PITCH
    return [
        sum((grid[top + y][x] == _FACT_INK) << y for y in range(_FACT_PITCH)) for x in range(len(grid[0]))
    ]


def harvest_fact_font(grids: dict[int, list[list[int]]], texts: dict[int, list[str]]) -> dict[str, list[int]]:
    """Cut the letters out of the sample entries."""
    font: dict[str, list[int]] = {}
    for index, lines in texts.items():
        for row, text in enumerate(lines):
            columns = _fact_columns(grids[index], row)
            runs, letters = _runs(columns), text.replace(" ", "")
            if len(runs) != len(letters):
                raise ValueError(f"sample {index} does not match its text: {text!r}")
            for ch, (a, b) in zip(letters, runs):
                font.setdefault(ch, columns[a:b])
    return font


def draw_fact_line(grid: list[list[int]], row: int, text: str, font: dict[str, list[int]], game_code: str) -> None:
    """Replace one line of a facts image, with the spacing of the originals."""
    top = _FACT_TOP + row * _FACT_PITCH
    for y in range(top, top + _FACT_PITCH - 1):
        grid[y] = [_FACT_PAPER] * len(grid[y])
    wide = game_code == "A2GE"
    x = 1 if wide or text.startswith("T") else 2
    previous = ""
    for ch in text:
        if ch != " ":
            if previous == " ":
                x += 6 if wide else 5 if ch.isupper() else 4
            elif previous:
                x += 2 if ch in ".'" or previous == ":" or (ch == ":" and not wide) else 1
            for column in font[ch]:
                for y in range(_FACT_PITCH):
                    if column >> y & 1:
                        grid[top + y][x] = _FACT_INK
                        if not column >> (y + 1) & 1:
                            grid[top + y + 1][x] = _FACT_SHADOW
                x += 1
        previous = ch


# A Court Record description is a 256x64 image: up to three lines in the dialogue font.
_DESC_STRIDE = 0x2034
_DESC_INK = 8
_DESC_LEFT = 18
_DESC_RIGHT = 246  # the widest original line ends here
# Offset of the first image and of the dialogue font in data.bin, and the image count.
DESCRIPTIONS = {
    "AGYE": (0x2B62684, 0x1BFC374, 176),
    "A2GE": (0xD49A3C, 0x120CA4, 156),
    "YG3E": (0xE421A4, 0x58920, 212),
}
_CHARMAP_KEY = {"AGYE": "AA1", "A2GE": "JFA", "YG3E": "T&T"}
# Marks that the originals draw with glyphs outside the dialogue font: (advance, pixels).
_HYPHEN = tuple((x, 5) for x in range(2, 6))
_QUOTE = ((3, 0), (6, 0), (2, 1), (5, 1), (1, 2), (4, 2))
_MARKS = {
    "AGYE": {"-": (8, _HYPHEN), '"': (8, _QUOTE)},
    "A2GE": {"-": (6, _HYPHEN), '"': (8, tuple(p for p in _QUOTE if p != (6, 0)))},
    "YG3E": {"-": (8, _HYPHEN), '"': (9, _QUOTE)},
}
_ACCENTS = {"\u00e9": ("e", ((4, 1), (3, 2))), "\u00e8": ("e", ((3, 1), (4, 2)))}


def render_description(lines: list[str], data_bin: bytes, game_code: str, widths: list[int]) -> list[list[int]]:
    """Draw a description. Letter positions match the original images exactly.

    `widths` is the dialogue font width table (charmap.extract_font_widths).
    """
    codes = charmap.CHAR_TO_DS[_CHARMAP_KEY[game_code]]
    marks = _MARKS[game_code]
    font = DESCRIPTIONS[game_code][1]
    grid = [[0] * 256 for _ in range(64)]
    for top, line in zip((0, 16, 32), lines, strict=False):
        pen = _DESC_LEFT
        for ch in line:
            ch, accent = _ACCENTS.get(ch, (ch, ()))
            if ch in marks:
                advance, pixels = marks[ch]
            else:
                index = codes[ch] - 0x80
                advance = widths[index]
                glyph = data_bin[font + index * 128 : font + index * 128 + 128]
                pixels = [
                    (x, y)
                    for y in range(16)
                    for x in range(16)
                    if glyph[(y & 8) * 8 + (x & 8) * 4 + (y & 7) * 4 + (x & 7) // 2] >> (4 * (x & 1)) & 15 == 3
                ]
            pixels = [*pixels, *accent]
            for x, y in pixels:
                if (pen & ~1) + x > _DESC_RIGHT:
                    raise ValueError(f"description line is too wide: {line!r}")
                grid[top + y][(pen & ~1) + x] = _DESC_INK
            pen += advance
    return grid


# ---------------------------------------------------------------------------
# Patcher
# ---------------------------------------------------------------------------

# Font sizes measured from the original images. Choices use 18 in every game.
_TOPIC_SIZE = {"AGYE": 18, "A2GE": 17, "YG3E": 17}


def hd_name(text: str) -> str:
    """Drop the age that the HD version adds to a profile name."""
    return re.sub(r" *\((Age|Dec)[^)]*\)", "", text).strip()


def patch_data_bin(data_bin: bytes, game_code: str, revisions: dict[str, dict], widths: list[int]) -> bytes:
    """Redraw labels in the English tables. Offsets and sizes do not change.

    `widths` is the dialogue font width table (charmap.extract_font_widths).
    """
    spec = GFX_SPECS[game_code]
    out = bytearray(data_bin)

    for key in ("sel", "ba"):
        table = getattr(spec, f"{key}_en")
        for index, text in revisions.get(key, {}).items():
            at = table.offset + index * table.stride
            header, grid, tail = decode_button_bundle(bytes(out[at : at + table.stride]), table.width, table.height)
            grid = render_button_text(grid, text, 0, 0, _TOPIC_SIZE[game_code])
            out[at : at + table.stride] = encode_button_bundle(header, grid, tail)

    for key in ("cho", "nolb"):
        changes = revisions.get(key)
        if not changes:
            continue
        offset = getattr(spec, f"{key}_en").offset
        entries, span = unpack_sub_archive(out, offset)
        if key == "nolb":
            path = _DEFAULT_HD_ROOT / spec.hd_dir / "scenario" / f"{spec.hd_prefix}_nolb_u.bin"
            texts = {i: hd_name(t) for i, t in load_hd_aux_table(path).items() if i not in changes}
            font = harvest_name_font([lz10.decompress(e) for e in entries], texts)
        for index, text in changes.items():
            if key == "nolb":
                raw = render_name(text, font)
            else:
                header, grid, tail = decode_button_bundle(lz10.decompress(entries[index]), 256, 32)
                raw = encode_button_bundle(header, render_button_text(grid, text, 20, 18, 18), tail)
            entries[index] = lz10.compress_optimal(raw)
        packed = pack_sub_archive(entries, align=4)
        for index, entry in enumerate(entries):
            if len(packed) <= span:
                break
            # Make room by recompressing other entries. Their images do not change.
            entries[index] = min(entry, lz10.compress_optimal(lz10.decompress(entry)), key=len)
            packed = pack_sub_archive(entries, align=4)
        if len(packed) > span:
            raise ValueError(f"{game_code} {key} grew from {span} to {len(packed)} bytes")
        out[offset : offset + span] = packed.ljust(span, b"\0")

    facts = revisions.get("facts", {})
    if facts:
        offset = spec.note_en.offset
        entries, span = unpack_sub_archive(out, offset)
        read = lambda index: decode_note_128x64(lz10.decompress(entries[index]))
        font = harvest_fact_font({i: read(i) for i in _FACT_SAMPLES[game_code]}, _FACT_SAMPLES[game_code])
        for index, lines in facts.items():
            grid = read(index)
            for row, text in enumerate(lines):
                if text is not None:
                    draw_fact_line(grid, row, text, font, game_code)
            entries[index] = lz10.compress_optimal(encode_note_128x64(grid))
        packed = pack_sub_archive(entries, align=4)
        if len(packed) > span:
            raise ValueError(f"{game_code} facts grew from {span} to {len(packed)} bytes")
        out[offset : offset + span] = packed.ljust(span, b"\0")

    base = DESCRIPTIONS[game_code][0]
    for index, lines in revisions.get("desc", {}).items():
        at = base + index * _DESC_STRIDE + 0x14
        pixels = encode_linear_4bpp(render_description(lines, data_bin, game_code, widths))
        out[at : at + len(pixels)] = pixels
    return bytes(out)
