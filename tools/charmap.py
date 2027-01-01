"""DS <-> Unicode character maps, font width extraction, and HD fallbacks."""

from __future__ import annotations

from typing import Iterable

# Exact offsets of the primary 256-byte glyph width table (glyph 0 = code 0x80)
# in each USA DS ROM's uncompressed arm9.bin.
FONT_WIDTH_TABLE_OFFSETS: dict[str, int] = {
    "AA1": 0xB3D08,
    "JFA": 0x94D04,
    "T&T": 0xAC2C0,
}

# Secondary font width table offsets (used for alternate/small text).
FONT_WIDTH_TABLE2_OFFSETS: dict[str, int | None] = {
    "AA1": None,
    "JFA": None,
    "T&T": 0xAC3E0,
}

# Width of a glyph that has no entry in the width table.
DEFAULT_GLYPH_WIDTH: int = 14

# The draw function stops at this column, so the game does not show further characters.
MAX_LINE_CHARS: int = 32

# Width limit of a line. Text starts at x = 9 and the screen ends at x = 256.
# The longest lines of the original scripts have the same width.
SAFE_MAX_LINE_WIDTH_PX: int = 246

# Width limit of the third line. The arrow that marks the end of a page is at its right end.
THIRD_LINE_WIDTH_PX: int = 238

# Base DS glyph code -> character mapping shared across AA1, JFA, and T&T.
_BASE_DS_TO_CHAR: dict[int, str] = {}
for _i in range(10):
    _BASE_DS_TO_CHAR[0x80 + _i] = chr(ord("0") + _i)
for _i in range(26):
    _BASE_DS_TO_CHAR[0x8A + _i] = chr(ord("A") + _i)
for _i in range(26):
    _BASE_DS_TO_CHAR[0xA4 + _i] = chr(ord("a") + _i)

_BASE_DS_TO_CHAR.update(
    {
        0xBE: "!",
        0xBF: "?",
        0x161: ".",
        0x165: "(",
        0x166: ")",
        0x16D: ":",
        0x16F: ",",
        0x170: "+",
        0x171: "/",
        0x172: "*",
        0x173: "'",
        0x177: "%",
        0x169: "\u201c",
        0x16A: "\u201d",
        0x16B: "\u25bc",
        0x16C: "\u25b2",
        0x174: "\u2013",
        0x175: "\u00b7",
        0x178: "\u2025",
        0x179: "~",
        0x17A: "\u300a",
        0x17B: "\u300b",
        0x17C: "&",
        0x17D: "\u2606",
        0x17E: "\u266a",
        0x17F: " ",
    }
)

# The last glyphs of each font, from the glyph images. All fonts have the same order.
# They start at another code in each game, and the later games have more of them.
_EXTRA_GLYPHS = "-\"[]$#><=\u25a0\u00e9\u00e1;\u00e7\u00e0\u00c7\u00fb\u00ee\u00e8\u00e2\u00f1\u00ef\u00ea"
_EXTRA_GLYPH_RANGES: dict[str, tuple[int, int]] = {"AA1": (0x180, 13), "JFA": (0x608, 15), "T&T": (0x681, 23)}

DS_TO_CHAR: dict[str, dict[int, str]] = {
    game: {**_BASE_DS_TO_CHAR, **{first + i: ch for i, ch in enumerate(_EXTRA_GLYPHS[:count])}}
    for game, (first, count) in _EXTRA_GLYPH_RANGES.items()
}
# The scripts of this game use the dash 0x174 as their hyphen.
DS_TO_CHAR["JFA"][0x174] = "-"

# Preferred DS glyph code for each character. The first code has priority.
CHAR_TO_DS: dict[str, dict[str, int]] = {
    game: {ch: code for code, ch in sorted(mapping.items(), reverse=True)} for game, mapping in DS_TO_CHAR.items()
}

# HD Trilogy stores accented Latin characters in Japanese/math Unicode slots
# (legacy Shift-JIS font remapping inside the Unity asset).
HD_LEGACY_UNICODE_MAP: dict[str, str] = {
    "\u2208": "é",  # ∈ -> é (décor, déjà vu)
    "\u2227": "à",  # ∧ -> à (déjà vu)
    "\u2200": "á",  # ∀ -> á (Que será será)
    "\u220B": "è",  # ∋ -> è (crème brûlée)
    "\u0426": "û",  # Ц -> û (brûlée)
    "\u043B": "ñ",  # л -> ñ (Español)
    "\u2282": "Ç",  # ⊂ -> Ç (Ça va)
    "\u2286": "ç",  # ⊆ -> ç (façade)
    "\u2191": "î",  # ↑ -> î (s'il vous plaît)
    "\u2193": "ï",  # ↓ -> ï (naïve)
    "\u03B5": "ê",  # ε -> ê (suprême)
    "\u03B1": "â",  # α -> â (pâté)
    "\u25C6": "■",  # ◆ -> ■ (credits)
}

# Clean ASCII / punctuation fallbacks for characters not present in a DS font.
UNICODE_FALLBACKS: dict[str, str] = {
    # Quotes and apostrophes
    "\u2018": "'",
    "\u2019": "'",
    "\u201A": "'",
    "\u201B": "'",
    "\u201C": '"',
    "\u201D": '"',
    "\u201E": '"',
    "\u201F": '"',
    "\u2032": "'",
    "\u2033": '"',
    "\u00AB": '"',
    "\u00BB": '"',
    "\u300A": '"',
    "\u300B": '"',
    # Dashes, hyphens, ellipses
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2013": "-",
    "\u2014": "--",
    "\u2015": "-",
    "\u2212": "-",
    "\u2025": "..",
    "\u2026": "...",
    # Spaces and CJK punctuation
    "\u00A0": " ",
    "\u3000": " ",
    "\u3001": ",",
    "\u3002": ".",
    "\u30FB": ".",
    # Symbols and decorations
    "\u25B2": "*",
    "\u25C7": "*",
    "\u2605": "*",
    "\u2606": "*",
    "\u266A": "*",
    "\u266B": "*",
    "\u2665": "*",
    "\u2661": "*",
    "\u2190": "<-",
    "\u2192": "->",
    "\u00AE": "(R)",
    "\u00B1": "+/-",
    "\u00B5": "u",
    "\u00B9": "1",
    "\u00A2": "c",
    "\u00A3": "L",
    "\u00A6": "/",
    "\u00A9": "(c)",
    "\u00AC": "-",
    "\u00B8": ",",
    "\u00D7": "x",
    "\u00F7": "/",
    # Punctuation not in every DS ROM
    ";": ",",
    "_": "-",
    "\\": "/",
    "|": "/",
    "`": "'",
    "^": "",
    "{": "(",
    "}": ")",
    "<": "(",
    ">": ")",
    "@": "at",
    "$": "S",
    "#": "No.",
    "=": "-",
    "[": "(",
    "]": ")",
    '"': "'",
    # Accented Latin -> base Latin fallback
    "à": "a", "á": "a", "â": "a", "ã": "a", "ä": "a", "å": "a", "ā": "a",
    "À": "A", "Á": "A", "Â": "A", "Ã": "A", "Ä": "A", "Å": "A",
    "ç": "c", "Ç": "C",
    "è": "e", "é": "e", "ê": "e", "ë": "e",
    "È": "E", "É": "E", "Ê": "E", "Ë": "E",
    "ì": "i", "í": "i", "î": "i", "ï": "i",
    "Ì": "I", "Í": "I", "Î": "I", "Ï": "I",
    "ñ": "n", "Ñ": "N",
    "ò": "o", "ó": "o", "ô": "o", "õ": "o", "ö": "o",
    "Ò": "O", "Ó": "O", "Ô": "O", "Õ": "O", "Ö": "O",
    "ù": "u", "ú": "u", "û": "u", "ü": "u",
    "Ù": "U", "Ú": "U", "Û": "U", "Ü": "U",
    "ý": "y", "ÿ": "y", "Ý": "Y",
    "ß": "ss",
}


def decode_hd_char(code: int, *, remap_legacy: bool = True) -> str:
    """Convert an HD .mdt text token code (u16 >= 0x80) to a Unicode character."""
    if code < 0x80:
        raise ValueError(f"Expected text token >= 0x80, got 0x{code:04x}")
    u = code - 0x80
    if 0xFF01 <= u <= 0xFF5E:
        return chr(u - 0xFEE0)
    if u == 0x3000:
        return " "
    ch = chr(u)
    if remap_legacy and ch in HD_LEGACY_UNICODE_MAP:
        return HD_LEGACY_UNICODE_MAP[ch]
    return ch


def decode_ds_codes(codes: Iterable[int], game: str) -> str:
    """Decode DS glyph token codes (>= 0x80) to a Unicode string."""
    mapping = DS_TO_CHAR[game]
    out: list[str] = []
    for code in codes:
        ch = mapping.get(code)
        out.append(ch if ch is not None else f"\\u<{code:04x}>")
    return "".join(out)


def encode_unicode_to_ds(
    text: str,
    game: str,
    *,
    track_fallbacks: dict[str, str] | None = None,
) -> list[int]:
    """Encode a Unicode string to DS glyph token codes for `game`.

    Characters missing from the target DS font are mapped via `UNICODE_FALLBACKS`
    (with ASCII control chars < 0x20 and DEL..0x9F dropped silently). If
    `track_fallbacks` is passed, records every fallback substitution used.
    """
    char_map = CHAR_TO_DS[game]
    out: list[int] = []

    for ch in text:
        # Normalize HD legacy remapped characters first if present directly.
        if ch in HD_LEGACY_UNICODE_MAP:
            mapped = HD_LEGACY_UNICODE_MAP[ch]
            if mapped in char_map:
                out.append(char_map[mapped])
                if track_fallbacks is not None:
                    track_fallbacks[ch] = mapped
                continue
            ch_work = mapped
        else:
            ch_work = ch

        if ch_work in char_map:
            out.append(char_map[ch_work])
            continue

        # Skip non-printable control characters if any leaked from raw data.
        o = ord(ch_work)
        if o < 0x20 or 0x7F <= o <= 0x9F:
            if track_fallbacks is not None:
                track_fallbacks[ch] = ""
            continue

        fb = UNICODE_FALLBACKS.get(ch_work)
        if fb is None:
            raise KeyError(
                f"No DS glyph or fallback for U+{ord(ch_work):04X} ({ch_work!r}) in {game}"
            )
        if track_fallbacks is not None:
            track_fallbacks[ch] = fb
        for fch in fb:
            if fch in char_map:
                out.append(char_map[fch])
            elif fch in UNICODE_FALLBACKS:
                for fch2 in UNICODE_FALLBACKS[fch]:
                    if fch2 in char_map:
                        out.append(char_map[fch2])

    return out


def extract_font_widths(
    arm9: bytes | bytearray,
    game: str,
    *,
    table: int = 1,
    region: str = "USA",
) -> list[int]:
    """Extract the glyph widths from an uncompressed arm9.bin. The index is the code - 0x80.

    The table has the 256 glyphs from 0x80 on, then the glyphs of _EXTRA_GLYPHS.
    The draw function uses DEFAULT_GLYPH_WIDTH for all codes between and after them.
    """
    norm_region = region.upper()
    if norm_region not in ("US", "USA"):
        raise ValueError(f"region must be 'USA', got {region!r}")

    if table == 1:
        off = FONT_WIDTH_TABLE_OFFSETS[game]
    elif table == 2:
        off = FONT_WIDTH_TABLE2_OFFSETS[game]
        if off is None:
            raise ValueError(f"Game {game!r} ({norm_region}) has no secondary font width table")
    else:
        raise ValueError(f"table must be 1 or 2, got {table}")
    first, count = _EXTRA_GLYPH_RANGES[game]
    end = off + 0x100 + count
    if end > len(arm9):
        raise ValueError(f"Font width table at 0x{off:x} exceeds arm9 size 0x{len(arm9):x}")
    gap = first - 0x80 - 0x100
    return [*arm9[off : off + 0x100], *[DEFAULT_GLYPH_WIDTH] * gap, *arm9[off + 0x100 : end]]


def measure_char_width(widths: list[int], code: int) -> int:
    """Return the pixel width of a single DS glyph token code (>= 0x80)."""
    index = code - 0x80
    return widths[index] if index < len(widths) else DEFAULT_GLYPH_WIDTH
