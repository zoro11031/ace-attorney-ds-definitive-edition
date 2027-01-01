"""Line and page layout of DS text boxes, and its validation."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

import charmap
import mdt

# mapping_usa.json uses GS1/GS2/GS3 while charmap.py uses AA1/JFA/T&T.
GAME_KEY_MAP: dict[str, str] = {
    "GS1": "AA1",
    "GS2": "JFA",
    "GS3": "T&T",
    "AA1": "AA1",
    "JFA": "JFA",
    "T&T": "T&T",
}

SPACE_CODE: int = 0x17F

# Opcodes that end/clear a text box and reset both line counter and pixel width.
BOX_RESET_OPCODES: frozenset[int] = frozenset({0x02, 0x0A, 0x0D, 0x2D, 0x2E})

# Boxes with these ends, or without one, continue without input.
AUTO_ADVANCE_OPCODES: frozenset[int] = frozenset({0x0D, 0x2E})
MAX_LINES: int = 3

NEWLINE = mdt.ControlToken(0x01)
PAGE = mdt.ControlToken(0x02)


def normalize_game_key(game: str) -> str:
    """Map GS1/GS2/GS3 or AA1/JFA/T&T to the charmap.py game key."""
    if game not in GAME_KEY_MAP:
        raise ValueError(f"Unknown game key: {game!r}")
    return GAME_KEY_MAP[game]


@dataclass
class WrapStats:
    """Counts recorded while the layout of text boxes is set."""

    lines_wrapped: int = 0  # boxes with other line breaks than HD
    page_breaks_inserted: int = 0


@dataclass
class ValidationResult:
    """Layout validation metrics for a token sequence or archive."""

    max_line_width_px: int = 0
    line_overflows: int = 0
    box_overflows: int = 0
    overflow_samples: list[str] | None = None


def _is_newline(tok: mdt.Token) -> bool:
    return isinstance(tok, mdt.ControlToken) and tok.opcode == 0x01


def _is_space(tok: mdt.Token) -> bool:
    return isinstance(tok, mdt.TextToken) and tok.code == SPACE_CODE


def split_boxes(tokens: list[mdt.Token]) -> list[tuple[list[mdt.Token], mdt.ControlToken | None]]:
    """Split a message token stream on box-reset opcodes."""
    boxes: list[tuple[list[mdt.Token], mdt.ControlToken | None]] = []
    cur: list[mdt.Token] = []
    for tok in tokens:
        if isinstance(tok, mdt.ControlToken) and tok.opcode in BOX_RESET_OPCODES:
            boxes.append((cur, tok))
            cur = []
        else:
            cur.append(tok)
    if cur or not boxes:
        boxes.append((cur, None))
    return boxes


def _lines(box: list[mdt.Token]) -> list[list[int]]:
    """Return the glyph codes of each line, without spaces at line ends and empty lines at the end."""
    lines: list[list[int]] = [[]]
    for tok in box:
        if _is_newline(tok):
            lines.append([])
        elif isinstance(tok, mdt.TextToken):
            lines[-1].append(tok.code)
    for line in lines:
        while line and line[-1] == SPACE_CODE:
            line.pop()
    while lines and not lines[-1]:
        lines.pop()
    return lines


def _strip_line_ends(box: list[mdt.Token]) -> list[mdt.Token]:
    """Remove the spaces at the ends of the lines."""
    out: list[mdt.Token] = []
    at_end = True
    for tok in reversed(box):
        if _is_space(tok) and at_end:
            continue
        if isinstance(tok, mdt.TextToken) or _is_newline(tok):
            at_end = _is_newline(tok)
        out.append(tok)
    return out[::-1]


def box_errors(box: list[mdt.Token], widths: list[int], *, max_width: int = charmap.SAFE_MAX_LINE_WIDTH_PX,
               arrow: bool = False) -> list[str]:
    """Return a description of each part of a text box that the game does not show correctly.

    With `arrow`, the third line must leave space for the arrow at the end of a page.
    """
    lines = _lines(box)
    errors = [f"box has {len(lines)} lines > {MAX_LINES}"] if len(lines) > MAX_LINES else []
    for n, line in enumerate(lines):
        limit = min(max_width, charmap.THIRD_LINE_WIDTH_PX) if arrow and n == MAX_LINES - 1 else max_width
        width = sum(charmap.measure_char_width(widths, c) for c in line)
        if width > limit:
            errors.append(f"line width {width}px > {limit}px")
        if len(line) > charmap.MAX_LINE_CHARS:
            errors.append(f"line has {len(line)} characters > {charmap.MAX_LINE_CHARS}")
    return errors


@dataclass
class _Gap:
    """A place between two words where the line can end."""

    tokens: list[mdt.Token]  # the spaces, newlines, and commands between the words
    before: str  # the characters next to the gap
    after: str

    @property
    def is_break(self) -> bool:
        return any(_is_newline(t) for t in self.tokens)

    @property
    def is_split_word(self) -> bool:
        """Whether a word with a hyphen is divided here."""
        return self.before[-1:] == "-" and self.before[-2:-1].isalpha() and self.after[:1].islower()

    @property
    def ends_sentence(self) -> bool:
        return self.before.rstrip("\"')\u201d")[-1:] in tuple(".!?:")

    def joined(self) -> list[mdt.Token]:
        if not self.is_break:
            return self.tokens
        commands = [t for t in self.tokens if not _is_newline(t) and not _is_space(t)]
        return commands if self.is_split_word else [*commands, mdt.TextToken(SPACE_CODE)]

    def broken(self, end: mdt.ControlToken) -> list[mdt.Token]:
        if self.is_break and end == NEWLINE:
            return self.tokens
        # The game removes the commands after a page break from the page before it.
        return [*(t for t in self.tokens if not _is_newline(t) and not _is_space(t)), end]

    def cost(self, end: mdt.ControlToken | None) -> int:
        """Return how much a line end, a page end, or no break is out of place here."""
        sentence = self.ends_sentence
        if end is None:
            # A break of HD after a sentence can have a meaning, for example before a caption.
            return 0 if not self.is_break else 60 if self.after[:1] == "[" else 25 if sentence else 5
        if end == PAGE:
            return 0 if sentence else 40 if self.before[-1:] in tuple(",;-") else 120
        if self.is_break or sentence:
            return 0
        if self.is_split_word or self.after[:1] == "-":
            return 30
        return 3 if self.before[-1:] in tuple(",;") else 8


def _split_words(body: list[mdt.Token], game_text) -> tuple[list[list[mdt.Token]], list[_Gap]]:
    """Split the text of a box into words and the gaps between them."""
    words: list[list[mdt.Token]] = [[]]
    gaps: list[list[mdt.Token]] = []
    i = 0
    while i < len(body):
        end = i
        # A gap continues over commands if another space or newline follows them.
        for k in range(i, len(body)):
            if isinstance(body[k], mdt.TextToken) and not _is_space(body[k]):
                break
            if _is_space(body[k]) or _is_newline(body[k]):
                end = k + 1
        starts_gap = _is_space(body[i]) or _is_newline(body[i])
        if starts_gap:
            gaps.append(body[i:end])
            words.append([])
            i = end
            continue
        words[-1].append(body[i])
        i += 1
        # A line can also end after a hyphen between two letters.
        if len(words[-1]) > 1 and i < len(body):
            around = [t for t in (words[-1] + body[i:i + 2]) if isinstance(t, mdt.TextToken)]
            text = game_text(around)
            here = len([t for t in words[-1] if isinstance(t, mdt.TextToken)])
            if text[here - 1:here] == "-" and text[here - 2:here - 1].isalpha() and here > 2 and text[here:here + 1].islower():
                gaps.append([])
                words.append([])
    texts = [game_text([t for t in w if isinstance(t, mdt.TextToken)]) for w in words]
    before = ""
    out = []
    for n, gap in enumerate(gaps):
        before += texts[n]
        out.append(_Gap(gap, before, next((t for t in texts[n + 1:] if t), "")))
    return words, out


def set_layout(
    box: list[mdt.Token], widths: list[int], game: str, stats: WrapStats, *, end: mdt.ControlToken | None
) -> list[mdt.Token]:
    """Return a changed text box with line breaks that fit the screen.

    The box keeps its own line breaks if all lines fit. Otherwise the breaks go to the
    places with the lowest cost. A page break is added only if three lines are not enough,
    and never to a box that continues without input: ValueError.
    """
    auto = end is None or end.opcode in AUTO_ADVANCE_OPCODES
    box = _strip_line_ends(box)
    if not box_errors(box, widths, arrow=not auto):
        return box

    first, last = (f(i for i, t in enumerate(box) if isinstance(t, mdt.TextToken)) for f in (min, max))
    prefix, body, suffix = box[:first], box[first:last + 1], box[last + 1:]
    words, gaps = _split_words(body, lambda toks: charmap.decode_ds_codes([t.code for t in toks], game))

    def build(start: int, stop: int, breaks: dict[int, mdt.ControlToken]) -> list[mdt.Token]:
        out = list(words[start])
        for g in range(start, stop):
            out += gaps[g].broken(breaks[g]) if g in breaks else gaps[g].joined()
            out += words[g + 1]
        return out

    def size(line: list[int]) -> int:
        return sum(charmap.measure_char_width(widths, c) for c in line)

    def best(start: int, stop: int, before: list[mdt.Token], arrow: bool) -> tuple[int, dict] | None:
        """Return the cost and the line breaks of the words from `start` to `stop` on one page."""
        found = None
        for count in range(MAX_LINES):
            for places in combinations(range(start, stop), count):
                breaks = dict.fromkeys(places, NEWLINE)
                page = before + build(start, stop, breaks)
                if box_errors(page, widths, arrow=arrow):
                    continue
                lines = [line for line in _lines(page) if line]
                longest = max(map(size, lines))
                cost = sum(gaps[g].cost(breaks.get(g)) for g in range(start, stop))
                cost += sum((longest - size(line)) ** 2 // 400 for line in lines) + 4 * count
                # A line with one word is out of place, unless the word is a sentence.
                ends = [start - 1, *places, stop]
                for a, b in zip(ends, ends[1:]):
                    if count and b == a + 1 and not (b < n and gaps[b].ends_sentence and (a < 0 or gaps[a].ends_sentence)):
                        cost += 40
                if found is None or cost < found[0]:
                    found = cost, breaks
        return found

    n = len(gaps)
    stats.lines_wrapped += 1
    no_lines = [t for t in prefix if not _is_newline(t)]  # without the empty lines above the text
    for before in (prefix, no_lines):
        result = best(0, n, before, not auto)
        if result:
            return before + build(0, n, result[1]) + suffix
    text = charmap.decode_ds_codes([c for line in _lines(box) for c in [*line, SPACE_CODE]], game)
    if auto:
        raise ValueError(f"text does not fit in a box that continues without input: {text!r}")
    pages = []
    for g in range(n):
        one, two = best(0, g, no_lines, True), best(g + 1, n, [], not auto)
        if one and two:
            pages.append((one[0] + two[0] + gaps[g].cost(PAGE), g, one[1] | {g: PAGE} | two[1]))
    if not pages:
        raise ValueError(f"text does not fit in two pages: {text!r}")
    stats.page_breaks_inserted += 1
    return no_lines + build(0, n, min(pages, key=lambda x: x[:2])[2]) + suffix


def validate_tokens(
    tokens: list[mdt.Token],
    widths: list[int],
    *,
    max_width: int = charmap.SAFE_MAX_LINE_WIDTH_PX,
    max_lines: int = MAX_LINES,
    label: str = "",
    original: list[mdt.Token] | None = None,
) -> ValidationResult:
    """Check the lines of each box of a message: pixels, characters, and number of lines.

    Empty lines after the text (space for the choices of 0x08 and 0x09) do not count.
    With `original`, boxes that are equal to a box of the original message are correct, and
    the third line of the other boxes must leave space for the arrow.
    """
    result = ValidationResult(overflow_samples=[])
    unchanged = [box for box, _ in split_boxes(original)] if original is not None else []
    for box, end in split_boxes(tokens):
        lines = _lines(box)
        if not lines:
            continue
        result.max_line_width_px = max(
            result.max_line_width_px, *(sum(charmap.measure_char_width(widths, c) for c in line) for line in lines))
        if box in unchanged:
            continue
        auto = end is None or end.opcode in AUTO_ADVANCE_OPCODES
        errors = box_errors(box, widths, max_width=max_width, arrow=original is not None and not auto)
        errors = [e for e in errors if not e.startswith("box")]
        result.line_overflows += len(errors)
        if len(lines) > max_lines:
            result.box_overflows += 1
            errors.append(f"box has {len(lines)} lines > {max_lines}")
        result.overflow_samples += [f"{label}: {e}" for e in errors][: 10 - len(result.overflow_samples)]
    return result
