#!/usr/bin/env python3
"""Regenerate asm/qol_labels.h, the text labels for the Options and backlog screens.

Labels are 64 to 256 pixels wide, 32 high, at 2bpp. The type matches the size and weight of the
"New Game" and "Episode 1" images in the ROMs. Needs Pillow and Nimbus Sans (gsfonts).
"""

import struct
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

FONT = "/usr/share/fonts/gsfonts/NimbusSans-Regular.otf"
OUT = Path(__file__).resolve().parent.parent / "asm" / "qol_labels.h"
H = 32

# Wording follows the HD Trilogy menus: a noun phrase for a label, one imperative
# sentence for a description, and a question that names the action for a prompt.
# (enum name, text, size, outlined, 64-pixel cells, centered)
LABELS = [
    ("LABEL_OPTIONS", "Options", 20, False, 2, True),
    # Names
    ("LABEL_ENHANCED", "Quality of Life", 13, True, 2, False),
    ("LABEL_SPEED", "Text Speed", 13, True, 2, False),
    ("LABEL_SKIP", "Hold B to Skip", 13, True, 2, False),
    ("LABEL_UNLOCK", "Unlock All Episodes", 13, True, 2, False),
    ("LABEL_AUTOPLAY", "Autoplay", 13, True, 1, False),
    # Text speeds, in the order of SPEED_* in asm/qol_options.c
    ("LABEL_2X", "2x", 16, False, 1, True),
    ("LABEL_NORMAL", "Normal", 16, False, 1, True),
    ("LABEL_INSTANT", "Instant", 16, False, 1, True),
    ("LABEL_1_5X", "1.5x", 16, False, 1, True),
    ("LABEL_3X", "3x", 16, False, 1, True),
    ("LABEL_4X", "4x", 16, False, 1, True),
    ("LABEL_ON", "On", 16, False, 1, True),
    ("LABEL_OFF", "Off", 16, False, 1, True),
    ("LABEL_ALL", "All", 16, False, 1, True),
    ("LABEL_READ", "Read", 16, False, 1, True),
    ("LABEL_YES", "Yes", 16, False, 1, True),
    ("LABEL_NO", "No", 16, False, 1, True),
    # Descriptions, in the order of the rows
    ("LABEL_ABOUT_ENHANCED", "Backlog (SELECT), Examine icons,\nand saving without quitting.", 12, True, 4, False),
    ("LABEL_ABOUT_SPEED", "Sets how fast dialogue is typed.", 12, True, 4, False),
    ("LABEL_ABOUT_AUTOPLAY", "Advances dialogue without a button press.", 12, True, 4, False),
    ("LABEL_ABOUT_SKIP", "Skips all text, or only text already read.", 12, True, 4, False),
    ("LABEL_ABOUT_UNLOCK", "Lets you start any episode.", 12, True, 4, False),
    ("LABEL_WARNING_1", "This game was intended to be", 16, False, 4, True),
    ("LABEL_WARNING_2", "played one episode at a time.", 16, False, 4, True),
    ("LABEL_WARNING_3", "Unlock all episodes anyway?", 16, False, 4, True),
    ("LABEL_VERSION_1", "This save is from a different", 16, False, 4, True),
    ("LABEL_VERSION_2", "version. If you continue, the", 16, False, 4, True),
    ("LABEL_VERSION_3", "chapter starts from the beginning.", 16, False, 4, True),
    ("LABEL_CONTINUE", "Continue", 16, False, 1, True),
    ("LABEL_CANCEL", "Cancel", 16, False, 1, True),
    ("LABEL_BACKLOG", "Backlog", 15, True, 1, False),
    ("LABEL_BACK", "Back", 16, True, 1, True),
]


def render(text: str, size: int, outlined: bool, w: int, centered: bool) -> list[int]:
    font = ImageFont.truetype(FONT, size)
    im = Image.new("L", (w, H), 0)
    draw = ImageDraw.Draw(im)
    lines = text.split("\n")
    length = max(draw.textlength(line, font=font) for line in lines)
    x = round((w - length) / 2) if centered else 2
    # The Options screen overlaps the first 8 lines of these cells with the last 8 of others.
    overlaps = size == 13 or (size == 16 and w == 64 and not outlined)
    baseline = 19 if size <= 13 else 20 if overlaps else 18
    assert x + length < w, text
    baselines = [baseline] if len(lines) == 1 else [11, 24]
    for y, line in zip(baselines, lines, strict=True):
        draw.text((x, y), line, fill=255, font=font, anchor="ls")
    if not outlined:  # 1..3 = ink ramp
        assert not overlaps or not any(im.crop((0, 0, w, 8)).tobytes() + im.crop((0, 24, w, H)).tobytes()), text
        return [round(p * 3 / 255) for p in im.tobytes()]
    halo = ImageChops.lighter(im, im.filter(ImageFilter.MaxFilter(3)))
    assert not overlaps or not any(halo.crop((0, 0, w, 8)).tobytes()), text
    # The Options screen stores other tiles below line 24, except in the first 3 cells of a description.
    assert not any(halo.crop((192 if size == 12 else 0, 24, w, H)).tobytes()), text
    # 1 = outline, 2 = blend, 3 = fill
    return [3 if p > 170 else 2 if p > 75 else 1 if h > 75 else 0 for p, h in zip(im.tobytes(), halo.tobytes())]


def compress(data: bytes) -> bytes:
    """Compress a cell for label_cell() in asm/qol_options.c.

    As in LZ10, a flag byte comes before 8 tokens. A token is a literal byte or a 16-bit
    reference: 7 bits of length - 2, then 9 bits of distance - 1. Blank areas are long, so
    this is smaller than LZ10.
    """
    size = len(data)
    cost, tokens = [0] * (size + 1), [(1, 0)] * size  # bits from here to the end; length, distance
    for i in reversed(range(size)):
        cost[i] = cost[i + 1] + 9
        longest, distance = 0, 0
        for back in range(1, i + 1):
            n = 0
            while i + n < size and n < 129 and data[i + n] == data[i + n - back]:
                n += 1
            if n > longest:
                longest, distance = n, back
        for n in range(2, longest + 1):
            if cost[i + n] + 17 < cost[i]:
                cost[i], tokens[i] = cost[i + n] + 17, (n, distance)
    out, count, i = bytearray(), 0, 0
    while i < size:
        if count % 8 == 0:
            flag_pos = len(out)
            out.append(0)
        length, distance = tokens[i]
        if distance:
            out[flag_pos] |= 0x80 >> count % 8
            out += struct.pack(">H", (length - 2) << 9 | distance - 1)
        else:
            out.append(data[i])
        i, count = i + length, count + 1
    return bytes(out)


def main() -> None:
    names, cells = [], []
    for name, text, size, outlined, count, centered in LABELS:
        names.append(f"{name} = {len(cells)}")
        px, w = render(text, size, outlined, count * 64, centered), count * 64
        for c in range(count):
            cell = [px[y * w + c * 64 + x] for y in range(H) for x in range(64)]
            cells.append([sum(cell[i + k] << (2 * k) for k in range(16)) for i in range(0, 64 * H, 16)])
    data, offsets = b"", []
    for cell in cells:
        offsets.append(len(data))
        data += compress(struct.pack("<128I", *cell))
    lines = [
        "/* Generated by tools/render_labels.py. Labels are one or more 64x32 cells at 2bpp,",
        " * leftmost pixel in the low bits. Each cell is compressed by compress(). */",
        "enum { " + ", ".join(names) + " };",
        "#define LABEL_CELL_SIZE 512u",
        "const u32 *label_cell(u32 cell); /* valid until the next call */",
        "#ifdef QOL_LABEL_DATA /* defined by one C file */",
        f"static const u16 LABEL_OFFSETS[{len(cells)}] = {{{','.join(map(str, offsets))}}};",
        f"static const u8 LABEL_DATA[{len(data)}] = {{",
        *(",".join(map(str, data[i : i + 32])) + "," for i in range(0, len(data), 32)),
        "};",
        "#endif",
    ]
    OUT.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
