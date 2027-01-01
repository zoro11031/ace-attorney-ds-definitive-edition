"""Transplant HD Trilogy script text into DS .mdt message token streams."""

from __future__ import annotations

import difflib
import re
import struct
from dataclasses import dataclass, field

import charmap
import mdt
import wrap

COLOR = 0x03
PAGE = 0x02
SPEED = 0x0B
WAIT = 0x0C
BUTTON_ICON = 0x7F
# Inside the text of a changed box, these commands and waits come from HD, because
# they belong to its words: newline, page, and color.
HD_LAYOUT_OPCODES: frozenset[int] = frozenset({0x01, 0x02, COLOR})
# Value of a pair of commands in _align(), in characters. A long run of equal text
# has priority over a few commands that HD moved.
COMMAND_WEIGHT = 10

# Flash and shake. They mark single words, so two of them must not come together.
SPREAD_OPCODES: frozenset[int] = frozenset({0x12, 0x27})

# GS1 sys_mes_u.mdt indices 2..8 shifted by 1 in HD (DS msg 2 merged into HD msg 8).
GS1_SYS_MES_SHIFT_INDICES: frozenset[int] = frozenset(range(2, 9))

# Boxes with this character are credits. They keep the names and the layout of the DS release.
CREDIT_MARK = "\u25a0"

# Errors in the text of HD: (game, file, message) -> (HD text, corrected text). The comment has the reason.
HD_CORRECTIONS: dict[tuple[str, str, int], tuple[str, str]] = {
    ("AA1", "sc2_0_text_u.mdt", 120): ("studios isn't", "studios aren't"),  # plural verb, as on DS
    ("AA1", "sc4_4b_text_u.mdt", 81): ("Gant lead", "Gant led"),  # past tense
    ("JFA", "sc1_3_0_text_u.mdt", 27): ("conciousness", "consciousness"),  # spelling
    ("JFA", "sc2_0_text_u.mdt", 146): ("whopee", "whoopee"),  # spelling
    ("JFA", "sc2_1_1_text_u.mdt", 21): ("mexican", "Mexican"),  # capital letter
    ("JFA", "sc2_3_0_text_u.mdt", 52): ("severly", "severely"),  # spelling
    ("JFA", "sc3_0_1_text_u.mdt", 67): ("glad share", "glad to share"),  # missing word
    ("JFA", "sc3_0_1_text_u.mdt", 199): ("yet to solved", "yet to solve"),  # infinitive
    ("JFA", "sc3_1_0_text_u.mdt", 81): ("such a annoying", "such an annoying"),  # article
    ("JFA", "sc3_2_0_text_u.mdt", 25): ("Look like you", "Looks like you"),  # verb form
    ("T&T", "sc0_1_text_u.mdt", 34): ("occured", "occurred"),  # spelling
    ("T&T", "sc0_1_text_u.mdt", 39): ("occured", "occurred"),  # spelling
    ("T&T", "sc2_2_text_u.mdt", 55): ("an DMH", "a DMH"),  # article
    ("T&T", "sc3_0_0_text_u.mdt", 46): ("scrumptous", "scrumptious"),  # spelling
    ("T&T", "sc3_0_1_text_u.mdt", 53): ("neighboorhood", "neighborhood"),  # spelling
    ("T&T", "sc4_1_1_text_u.mdt", 36): ("had  died", "had died"),  # two spaces
    ("T&T", "sc4_3_0_text_u.mdt", 39): ("unambigious", "unambiguous"),  # spelling
    ("T&T", "sc4_2_1b_text_u.mdt", 189): ("Hey, pall!", "Hey, pal!"),  # spelling
}

# "Do not turn the system off" of HD is wider than the save panel. The DS text fits.
KEPT_MESSAGES = frozenset({("JFA", "sys_mes_u.mdt", 8), ("T&T", "sys_mes_u.mdt", 8)})

# Pauses after the text of a box that continues without input: (game, file, message) -> (box, frames).
# HD has a longer text here than DS, and removes it after 7 frames.
ADDED_PAUSES: dict[tuple[str, str, int], tuple[int, int]] = {
    ("AA1", "sc2_1_text_u.mdt", 51): (25, 50),  # "Eh!? ME!?"
}

# Commands that build_usa_roms.py adds to system messages: {message: commands}.
# These move the text of the save and erase questions to the center of the panel.
ONE_LINE_PROMPT_POSITION = mdt.ControlToken(0x48, (9, 54))
ADDED_SYSTEM_COMMANDS: dict[int, list[mdt.ControlToken]] = {
    1: [ONE_LINE_PROMPT_POSITION], 4: [ONE_LINE_PROMPT_POSITION],
}

# Characters that look different in the two versions and have the same meaning.
_SAME_CHARS = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2010": "-", "\u2011": "-",
    "\u2013": "-", "\u2014": "-", "\u2015": "-", "\u2026": "...", "\u00a0": " ", "\u3000": " ",
})

_WS_RE = re.compile(r"\s+")


@dataclass
class MessageDiff:
    """Record describing what happened to one aligned message."""

    hd_file: str
    ds_msg_index: int
    hd_msg_index: int
    status: str  # unchanged | ported | skipped_unmapped | skipped_stub | skipped_sys_mes_shift | skipped_structural
    before_text: str = ""
    after_text: str = ""
    lines_wrapped: int = 0
    page_breaks_inserted: int = 0
    note: str = ""


@dataclass
class ScenarioResult:
    """Aggregated stats and modified bytes for one ported scenario."""

    hd_file: str
    scenario_index: int
    ds_n_msg: int
    hd_n_msg: int
    total_aligned: int = 0
    ported: int = 0
    unchanged: int = 0
    skipped_unmapped: int = 0
    skipped_stub: int = 0  # messages that only DS has
    jump_labels: int = 0  # header entries that are no messages
    skipped_sys_mes_shift: int = 0
    skipped_structural: int = 0
    lines_wrapped: int = 0
    page_breaks_inserted: int = 0
    fallbacks_used: dict[str, str] = field(default_factory=dict)
    diffs: list[MessageDiff] = field(default_factory=list)
    # Tracks which DS message indices were actually modified (for strict validation).
    modified_ds_indices: list[int] = field(default_factory=list)
    patched_bytes: bytes = b""


def _visible_text_ds(tokens: list[mdt.Token], game: str) -> str:
    out: list[str] = []
    for t in tokens:
        if isinstance(t, mdt.TextToken):
            out.append(charmap.decode_ds_codes([t.code], game))
        elif t.opcode == 0x01:
            out.append(" ")
        elif t.opcode == 0x02:
            out.append(" [PAGE] ")
        elif t.opcode in (0x0A, 0x2D, 0x2E):
            out.append(f" [{t.name}] ")
    return _WS_RE.sub(" ", "".join(out)).strip()


def _visible_text_hd(tokens: list[mdt.Token]) -> str:
    out: list[str] = []
    for t in tokens:
        if isinstance(t, mdt.TextToken):
            out.append(charmap.decode_hd_char(t.code))
        elif t.opcode == 0x01:
            out.append(" ")
        elif t.opcode == 0x02:
            out.append(" [PAGE] ")
        elif t.opcode in (0x0A, 0x2D, 0x2E):
            out.append(f" [{t.name}] ")
    return _WS_RE.sub(" ", "".join(out)).strip()


def _norm_compare_text(text: str) -> str:
    """Return the text for a comparison of DS and HD: without differences of quotes, dashes, and spaces."""
    return _WS_RE.sub(" ", text.translate(_SAME_CHARS)).strip()


def _has_unmapped_hd_char(tokens: list[mdt.Token], game: str) -> list[tuple[str, str]]:
    """Return (char, code point) of the HD characters that DS `game` has no glyph or substitute for."""
    chars = [charmap.decode_hd_char(t.code) for t in tokens if isinstance(t, mdt.TextToken)]
    known = charmap.CHAR_TO_DS[game].keys() | charmap.UNICODE_FALLBACKS.keys()
    return [(ch, f"U+{ord(ch):04X}") for ch in chars if ch not in known and ord(ch) >= 0x20 and not 0x7F <= ord(ch) <= 0x9F]


def _correct_hd_text(tokens: list[mdt.Token], wrong: str, right: str) -> list[mdt.Token]:
    """Replace an error in the HD text. The commands stay at their characters."""
    places = [i for i, t in enumerate(tokens) if isinstance(t, mdt.TextToken) or t.opcode in (0x01, PAGE)]
    text = "".join(charmap.decode_hd_char(tokens[i].code) if isinstance(tokens[i], mdt.TextToken) else " " for i in places)
    if text.count(wrong) != 1:
        raise ValueError(f"the HD text has {wrong!r} {text.count(wrong)} times")
    # Only the characters that differ are replaced.
    same = next((n for n, (a, b) in enumerate(zip(wrong, right)) if a != b), min(len(wrong), len(right)))
    rest = min(len(wrong), len(right)) - same
    tail = next((n for n in range(rest) if wrong[-1 - n] != right[-1 - n]), rest)
    start = text.index(wrong) + same
    old = places[start:start + len(wrong) - same - tail]
    new = [mdt.TextToken((0x3000 if c == " " else ord(c) + 0xFEE0) + 0x80) for c in right[same:len(right) - tail]]
    at = places[start]
    return tokens[:at] + new + [t for i, t in enumerate(tokens[at:], at) if i not in old]


def _text_body(box: list[mdt.Token]) -> tuple[int, int]:
    """Return the range from the first to the last character of a box."""
    text = [i for i, t in enumerate(box) if isinstance(t, mdt.TextToken)]
    return (text[0], text[-1] + 1) if text else (0, 0)


def _is_effect(t: mdt.Token) -> bool:
    return isinstance(t, mdt.ControlToken) and t.opcode not in HD_LAYOUT_OPCODES


def _color_after(tokens: list[mdt.Token], color: int = 0) -> int:
    """Return the text color after `tokens`. A page break or a new box does not reset it."""
    for t in tokens:
        if isinstance(t, mdt.ControlToken) and t.opcode == COLOR:
            color = t.args[0]
    return color


def _read_button_icons(tokens: list[mdt.Token]) -> list[mdt.Token]:
    """Return HD tokens in which each button icon has its number as an argument.

    HD uses 0x7F alone as an empty command, and with a number (0 to 3) and a color
    command as a button icon. mdt.parse() reads the number as a separate command, for
    example as a page break.
    """
    for i, t in enumerate(tokens):
        if isinstance(t, mdt.ControlToken) and t.opcode == BUTTON_ICON:
            rest = b"".join(x.encode() for x in tokens[i + 1:])
            if len(rest) < 4:
                break
            number, following = struct.unpack_from("<2H", rest)
            if number <= 3 and following == COLOR:
                icon = mdt.ControlToken(BUTTON_ICON, (number,))
                return [*tokens[:i], icon, *_read_button_icons(mdt.parse_tokens(rest[2:])[0])]
    return tokens


def _align_key(t: mdt.Token, decode) -> str | mdt.ControlToken | None:
    """Return what _align() compares: a character, a command, or None for a color."""
    if isinstance(t, mdt.TextToken):
        return _norm_compare_text(decode(t.code)).lower() or " "
    if t.opcode in (0x01, 0x02):
        return " "
    return t if _is_effect(t) else None


def _align(a: list, b: list) -> list[tuple[int, int]]:
    """Return the index pairs of the best alignment of two _align_key() lists.

    The pairs rise in both lists. A pair of commands counts as much as
    COMMAND_WEIGHT characters.
    """

    def score(x, y) -> int:
        if x is None or y is None or isinstance(x, str) or isinstance(y, str):
            return int(x == y and x is not None)
        return (COMMAND_WEIGHT + (x.args == y.args)) if x.opcode == y.opcode else 0

    # The equal start of both lists needs no search.
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    pairs = [(k, k) for k in range(i) if a[k] is not None]
    j = i
    best = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for k in range(len(a) - 1, i - 1, -1):
        row, below = best[k], best[k + 1]
        for m in range(len(b) - 1, j - 1, -1):
            s = score(a[k], b[m])
            row[m] = max(below[m], row[m + 1], below[m + 1] + s if s else 0)
    while i < len(a) and j < len(b):
        s = score(a[i], b[j])
        if s and best[i][j] == best[i + 1][j + 1] + s:
            pairs.append((i, j))
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            i += 1
        else:
            j += 1
    # Move a lone character next to the pair after it if the score stays the same.
    for k in range(len(pairs) - 2, -1, -1):
        (i, j), (i2, j2) = pairs[k], pairs[k + 1]
        alone = k == 0 or pairs[k - 1] != (i - 1, j - 1)
        if alone and isinstance(a[i], str) and a[i2 - 1] == b[j2 - 1] == a[i]:
            pairs[k] = (i2 - 1, j2 - 1)
    return _without_short_runs(pairs, a)


def _without_short_runs(pairs: list[tuple[int, int]], keys: list) -> list[tuple[int, int]]:
    """Remove runs of fewer than 4 characters, which are equal by chance in different words."""
    runs: list[list[tuple[int, int]]] = []
    for i, j in pairs:
        if runs and isinstance(keys[i], str) and runs[-1][-1] == (i - 1, j - 1) and isinstance(keys[i - 1], str):
            runs[-1].append((i, j))
        else:
            runs.append([(i, j)])
    return [p for run in runs if len(run) > 3 or not isinstance(keys[run[0][0]], str) for p in run]


def _text(keys: list, start: int, end: int) -> str:
    return "".join(k for k in keys[start:end] if isinstance(k, str))


def _at_word_edge(keys: list, i: int) -> bool:
    return _text(keys, 0, i)[-1:] in ("", " ") or _text(keys, i, len(keys))[:1] in ("", " ")


def _inside_word(keys: list, i: int) -> bool:
    return _text(keys, 0, i)[-1:].isalnum() and _text(keys, i, len(keys))[:1].isalnum()


def _place_commands(ds_keys: list, hd_keys: list) -> tuple[dict[int, int], dict[int, list[int]]]:
    """Find the place in the HD text of each command of a DS text, in the DS order.

    Return {HD index: DS index} for the commands that replace an HD command, and
    {HD index: [DS index, ...]} for the commands that go before an HD token.
    """
    pairs = _align(ds_keys, hd_keys)
    matched = {i: j for i, j in pairs if isinstance(ds_keys[i], mdt.ControlToken)}
    place: dict[int, int] = {}
    last_ds = last_hd = 0  # the previous command, or the start of the text
    for i, key in enumerate(ds_keys):
        if not isinstance(key, mdt.ControlToken):
            continue
        if i in matched:
            place[i], last_ds, last_hd = matched[i], i, matched[i] + 1
            continue
        if key.opcode == WAIT:
            continue
        # The proportional place between the aligned neighbors.
        a, x = max((p for p in pairs if p[0] < i), default=(-1, -1))
        b, y = min((p for p in pairs if p[0] > i), default=(len(ds_keys), len(hd_keys)))
        before, total = len(_text(ds_keys, a + 1, i)), len(_text(ds_keys, a + 1, b))
        goal = round(len(_text(hd_keys, x + 1, y)) * (before / total if total else 1))
        at = max(x + 1, last_hd)
        while at < y and (
            len(_text(hd_keys, x + 1, at)) < goal or (_at_word_edge(ds_keys, i) and not _at_word_edge(hd_keys, at))
        ):
            at += 1
        # Commands with a word between them, such as two flashes, stay apart if there is space.
        if _text(ds_keys, last_ds, i).strip() and not _text(hd_keys, last_hd, at).strip():
            limit = min((j for k, j in matched.items() if k > i), default=len(hd_keys) + 1)
            at = next((p for p in range(at, limit) if _text(hd_keys, last_hd, p).strip() and _at_word_edge(hd_keys, p)), at)
        place[i], last_ds, last_hd = at, i, at
    _spread_effects(ds_keys, hd_keys, place, matched)
    inserted: dict[int, list[int]] = {}
    for i, at in place.items():
        if i not in matched:
            if _inside_word(hd_keys, at) and not _inside_word(ds_keys, i):
                raise ValueError(f"command {ds_keys[i].opcode:#04x} is inside a word of {_text(hd_keys, 0, len(hd_keys))!r}")
            inserted.setdefault(at, []).append(i)
    return {j: i for i, j in matched.items()}, inserted


def _spread_effects(ds_keys: list, hd_keys: list, place: dict[int, int], matched: dict[int, int]) -> None:
    """Move flashes and shakes that have a word between them on DS and no word in the new text.

    `place` has the HD index of each DS command. The commands of a run of flashes and shakes
    go to the edges of words with the lowest sum of distances, and are removed from `matched`.
    """
    order = list(place)
    runs: list[list[int]] = [[]]
    for i in order:
        if ds_keys[i].opcode in SPREAD_OPCODES:
            runs[-1].append(i)
        elif runs[-1]:
            runs.append([])
    for run in filter(None, runs):
        groups: list[list[int]] = []  # commands without a word between them on DS
        for i in run:
            if groups and not _text(ds_keys, groups[-1][-1], i).strip():
                groups[-1].append(i)
            else:
                groups.append([i])
        # Two commands that are together in HD stay there.
        neighbors = [(a[-1], b[0]) for a, b in zip(groups, groups[1:])]
        if all(a in matched and b in matched or _text(hd_keys, place[a], place[b]).strip() for a, b in neighbors):
            continue
        before, after = order.index(run[0]) - 1, order.index(run[-1]) + 1
        start = place[order[before]] + (order[before] in matched) if before >= 0 else 0
        end = place[order[after]] if after < len(order) else len(hd_keys)
        in_hd = {place[i] for i in run if i in matched}
        slots: list[int] = []
        for p in range(start, end + 1):
            if (p in in_hd or _at_word_edge(hd_keys, p)) and (not slots or _text(hd_keys, slots[-1], p).strip()):
                slots.append(p)

        def distance(i: int, p: int) -> int:
            return len(_text(hd_keys, min(p, place[i]), max(p, place[i])))

        # best[s]: the lowest cost of the groups so far if the last one is at slot s.
        best = [(0, [])] * len(slots)
        for n, group in enumerate(groups):
            new = []
            for s, p in enumerate(slots):
                shared = [(best[s][0] + 1000, best[s][1])] if n else [(0, [])]
                cost, chosen = min(shared + (best[:s] if n else []), key=lambda x: x[0])
                new.append((cost + sum(distance(i, p) for i in group), [*chosen, p]))
            best = new
        if not best:
            continue
        for group, p in zip(groups, min(best, key=lambda x: x[0])[1]):
            for i in group:
                matched.pop(i, None)
                place[i] = p


def _merge_body(
    ds_body: list[mdt.Token], hd_body: list[mdt.Token], game: str, fallbacks_used: dict[str, str]
) -> list[mdt.Token]:
    """Return the HD text with the DS commands at the matching words, in the DS order.

    The two texts are aligned as one sequence of characters and commands, so the
    commands cannot change their order. Waits follow the HD text: waits that only
    HD has are added, and waits that only DS has are left out. Other commands that
    only HD has are left out.
    """
    replaced, inserted = _place_commands(
        [_align_key(t, lambda c: charmap.decode_ds_codes([c], game)) for t in ds_body],
        [_align_key(t, charmap.decode_hd_char) for t in hd_body],
    )
    # HD has a few curved quotes. A box with straight quotes on DS or in HD gets only straight quotes.
    ds_codes = {t.code for t in ds_body if isinstance(t, mdt.TextToken)}
    hd_chars = {charmap.decode_hd_char(t.code) for t in hd_body if isinstance(t, mdt.TextToken)}
    straight = charmap.CHAR_TO_DS[game]['"'] in ds_codes or '"' in hd_chars
    out: list[mdt.Token] = []
    for j, t in enumerate(hd_body):
        out += [ds_body[i] for i in inserted.get(j, [])]
        if isinstance(t, mdt.TextToken):
            ch = charmap.decode_hd_char(t.code)
            if straight and ch in "\u201c\u201d":
                ch = '"'
            codes = charmap.encode_unicode_to_ds(ch, game, track_fallbacks=fallbacks_used)
            out += [mdt.TextToken(c) for c in codes]
        elif j in replaced:
            out.append(ds_body[replaced[j]])
        elif t.opcode in HD_LAYOUT_OPCODES - {0x02} or t.opcode == WAIT:
            out.append(t)
    return out + [ds_body[i] for i in inserted.get(len(hd_body), [])]


def _transplant_box(
    ds_box: list[mdt.Token],
    hd_box: list[mdt.Token],
    game: str,
    fallbacks_used: dict[str, str],
    ds_color: int,
    hd_color: int,
) -> list[mdt.Token]:
    """Replace the text run inside a single DS box with HD text.

    Preserves all DS leading and trailing control codes (speaker, bg, anim,
    BGM, SFX, waits, shakes, color resets, leading vertical-centering newlines).
    `ds_color` and `hd_color` are the text colors at the start of the boxes. The
    text gets the colors of HD, and the box ends with the color of the DS box.
    """
    ds_has_txt = any(isinstance(t, mdt.TextToken) for t in ds_box)
    hd_has_txt = any(isinstance(t, mdt.TextToken) for t in hd_box)

    if not hd_has_txt:
        return list(ds_box)

    # Preserve DS button tutorial wording when HD uses dynamic button icon (0x7F).
    if any(isinstance(t, mdt.ControlToken) and t.opcode == BUTTON_ICON for t in hd_box):
        return list(ds_box)

    # Credits.
    if CREDIT_MARK in _visible_text_ds(ds_box, game):
        return list(ds_box)

    start, end = _text_body(ds_box) if ds_has_txt else (len(ds_box), len(ds_box))
    hd_start, hd_end = _text_body(hd_box)
    prefix, suffix = ds_box[:start], ds_box[end:]
    body = _merge_body(ds_box[start:end], hd_box[hd_start:hd_end], game, fallbacks_used)
    # A color command of HD can be outside its text, next to the first or last character.
    first_color = _color_after(hd_box[:hd_start], hd_color)
    if first_color != _color_after(prefix, ds_color):
        body.insert(0, mdt.ControlToken(COLOR, (first_color,)))
    last_color = _color_after(ds_box, ds_color)
    if last_color != _color_after(prefix + body + suffix, ds_color):
        body.append(mdt.ControlToken(COLOR, (last_color,)))
    return prefix + body + suffix


def _add_pause(tokens: list[mdt.Token], box: int, frames: int) -> list[mdt.Token]:
    """Add a pause after the last character of a box."""
    start = sum(len(b) + 1 for b, _ in wrap.split_boxes(tokens)[:box])
    at = start + _text_body(wrap.split_boxes(tokens)[box][0])[1]
    return [*tokens[:at], mdt.ControlToken(WAIT, (frames,)), *tokens[at:]]


def _transplant_message_tokens(
    ds_tokens: list[mdt.Token],
    hd_tokens: list[mdt.Token],
    game: str,
    widths: list[int],
    fallbacks_used: dict[str, str],
) -> tuple[list[mdt.Token] | None, str, wrap.WrapStats]:
    """Transplant HD text into DS tokens for one message.

    Returns (new_tokens, status, wrap_stats). `new_tokens` is None when the
    original DS tokens should be kept verbatim.
    """
    ds_norm = _norm_compare_text(_visible_text_ds(ds_tokens, game))
    hd_norm = _norm_compare_text(_visible_text_hd(hd_tokens))
    if ds_norm == hd_norm:
        return None, "unchanged", wrap.WrapStats()

    bad = _has_unmapped_hd_char(hd_tokens, game)
    if bad:
        return None, "skipped_unmapped", wrap.WrapStats()

    ds_boxes = wrap.split_boxes(ds_tokens)
    hd_boxes = wrap.split_boxes(hd_tokens)

    if len(ds_boxes) != len(hd_boxes):
        return None, "skipped_structural", wrap.WrapStats()

    # Verify that the boxes end with the same commands. A page end (0x02) and the end of a
    # speaker's turn (0x2D) can differ. The message keeps the commands of DS.
    for (_, d_term), (_, h_term) in zip(ds_boxes, hd_boxes):
        d_op, h_op = (t.opcode if t else None for t in (d_term, h_term))
        if d_op != h_op and {d_op, h_op} != {0x02, 0x2D}:
            return None, "skipped_structural", wrap.WrapStats()

    merged_boxes: list[mdt.Token] = []
    any_changed = False
    total_stats = wrap.WrapStats()
    ds_color = hd_color = 0

    for (ds_b, d_term), (hd_b, _) in zip(ds_boxes, hd_boxes):
        ds_bnorm = _norm_compare_text(_visible_text_ds(ds_b, game))
        hd_bnorm = _norm_compare_text(_visible_text_hd(hd_b))
        new_box = list(ds_b)
        if ds_bnorm != hd_bnorm:
            new_box = _transplant_box(ds_b, hd_b, game, fallbacks_used, ds_color, hd_color)
        if new_box != ds_b:
            any_changed = True
            new_box = wrap.set_layout(new_box, widths, game, total_stats, end=d_term)
        merged_boxes.extend(new_box)
        ds_color, hd_color = _color_after(ds_b, ds_color), _color_after(hd_b, hd_color)
        if d_term is not None:
            merged_boxes.append(d_term)

    if not any_changed:
        return None, "unchanged", wrap.WrapStats()
    return merged_boxes, "ported", total_stats


def _parse_stale_tail_ds(
    ds_raw: bytes, ds_n_msg: int, hd_n_msg: int, game: str | None = None
) -> tuple[list[int], list[int], bytes, list[mdt.MessageSegment]]:
    """Parse a GS3 *_b/*_c DS .mdt retaining its parent's stale trailing offsets."""
    offsets = list(struct.unpack_from(f"<{ds_n_msg}I", ds_raw, 4))
    hdr_end = 4 + ds_n_msg * 4
    valid_offsets = offsets[:hd_n_msg]
    stale_tail = offsets[hd_n_msg:]
    preamble = ds_raw[hdr_end : valid_offsets[0]] if valid_offsets and valid_offsets[0] > hdr_end else b""
    segments: list[mdt.MessageSegment] = []
    for i in range(hd_n_msg):
        start = valid_offsets[i]
        end = valid_offsets[i + 1] if i + 1 < hd_n_msg else len(ds_raw)
        toks, rem = mdt.parse_tokens(ds_raw[start:end], game)
        segments.append(mdt.MessageSegment(offset=start, tokens=toks, raw_remainder=rem))
    return valid_offsets, stale_tail, preamble, segments


def _encode_stale_tail_ds(
    valid_offsets: list[int],
    stale_tail: list[int],
    preamble: bytes,
    segments: list[mdt.MessageSegment],
) -> bytes:
    """Serialize a GS3 *_b/*_c DS .mdt preserving stale trailing offset entries verbatim."""
    n_msg = len(valid_offsets) + len(stale_tail)
    hdr_end = 4 + n_msg * 4
    body = bytearray(preamble)
    new_valid: list[int] = []
    for seg in segments:
        new_valid.append(hdr_end + len(body))
        body.extend(seg.encode())
    header = bytearray(hdr_end)
    struct.pack_into("<I", header, 0, n_msg)
    all_offsets = new_valid + list(stale_tail)
    struct.pack_into(f"<{n_msg}I", header, 4, *all_offsets)
    return bytes(header) + bytes(body)


JUMP_IF = 0x35  # args: flags, target. Without JUMP_TO_LABEL the target is a byte offset in the message.
JUMP_TO_LABEL = 0x80
LABEL_OPS = frozenset({0x36, 0x78, 0x7A})  # jumps with a header index as their argument
TURN_OPS = frozenset({0x0A, 0x0D, 0x2D, 0x2E})  # the port never adds or removes these


def _offsets(tokens: list[mdt.Token]) -> list[int]:
    """Byte offset of each token, then the length of the message."""
    out = [0]
    for t in tokens:
        out.append(out[-1] + len(t.encode()))
    return out


def _local_jumps(tokens: list[mdt.Token]) -> list[int]:
    return [
        i for i, t in enumerate(tokens)
        if isinstance(t, mdt.ControlToken) and t.opcode == JUMP_IF and not t.args[0] & JUMP_TO_LABEL
    ]


def move_offset(old: list[mdt.Token], new: list[mdt.Token], offset: int) -> int:
    """Return the offset in `new` of the command that is at `offset` in `old`."""
    index = _offsets(old).index(offset)  # ValueError if it is inside a command

    def turns(tokens: list[mdt.Token]) -> list[int]:
        ends = [i + 1 for i, t in enumerate(tokens) if isinstance(t, mdt.ControlToken) and t.opcode in TURN_OPS]
        return [0, *ends, len(tokens)]

    old_turns, new_turns = turns(old), turns(new)
    if len(old_turns) != len(new_turns):
        raise ValueError("the messages have different turns")
    turn = max(i for i, start in enumerate(old_turns) if start <= index)
    start, new_start = old_turns[turn], new_turns[turn]
    if index != start:
        def keys(tokens: list[mdt.Token]) -> list:
            return [t.args[0] if isinstance(t, mdt.ControlToken) and t.opcode == JUMP_IF else t for t in tokens]

        blocks = difflib.SequenceMatcher(
            None, keys(old[start:old_turns[turn + 1]]), keys(new[new_start:new_turns[turn + 1]]), False
        ).get_matching_blocks()
        index -= start
        # The target itself, or the end of the command before it.
        found = [b.b + index - b.a for b in blocks if b.a <= index < b.a + b.size]
        found += [b.b + index - b.a for b in blocks if b.size and index == b.a + b.size]
        if not found:
            raise ValueError(f"no counterpart for the jump target at offset {offset}")
        new_start += found[0]
    return _offsets(new)[new_start]


def _move_local_jumps(old: list[mdt.Token], new: list[mdt.Token]) -> None:
    """Point the jumps in `new` at the commands that the jumps in `old` point at."""
    old_jumps, new_jumps = _local_jumps(old), _local_jumps(new)
    if [old[i].args[0] for i in old_jumps] != [new[i].args[0] for i in new_jumps]:
        raise ValueError("the messages have different jumps")
    for i, j in zip(old_jumps, new_jumps):
        flags, target = old[i].args
        new[j] = mdt.ControlToken(JUMP_IF, (flags, move_offset(old, new, target & ~1) | (target & 1)))


def label_references(messages: list[list[mdt.Token]]) -> set[int]:
    """Return the header indices of the labels that the commands of `messages` jump to."""
    return {
        t.args[0] if t.opcode in LABEL_OPS else t.args[1]
        for tokens in messages for t in tokens
        if isinstance(t, mdt.ControlToken)
        and (t.opcode in LABEL_OPS or t.opcode == JUMP_IF and t.args[0] & JUMP_TO_LABEL)
    }


def _move_labels(
    entries: list[int],
    labels: list[int],
    old_tokens: dict[int, list[mdt.Token]],
    new_tokens: dict[int, list[mdt.Token]],
) -> None:
    """Update the header entries that are jump labels: (message << 16) | byte offset.

    `labels` has the indices of these entries. The other arguments have the original
    and the new tokens of the changed messages, by header index.
    """
    for i in labels:
        msg = entries[i] >> 16
        if msg in old_tokens:
            entries[i] = msg << 16 | move_offset(old_tokens[msg], new_tokens[msg], entries[i] & 0xFFFF)


def load_script(raw: bytes, scenario: dict, game: str | None = None) -> tuple[list[int], list[list[mdt.Token]], dict[int, int]]:
    """Return the header entries, the tokens of each message, and the labels {index: entry} of a DS script."""
    if scenario["alignment"]["type"] == "stale_parent_offset_tail":
        valid, tail, _, segments = _parse_stale_tail_ds(raw, scenario["ds_n_msg"], scenario["hd_n_msg"], game)
        messages = [seg.tokens for seg in segments]
        entries = valid + tail
        # The other entries after the valid ones belong to the parent script and are not used.
        return entries, messages, {i: entries[i] for i in label_references(messages) if i >= len(valid)}
    script = mdt.parse(raw, game)
    starts = {seg.offset for seg in script.segments}
    messages = [script.get_tokens(i) for i in range(script.n_msg)]
    return script.offsets, messages, {i: e for i, e in enumerate(script.offsets) if e not in starts}


def _split_after(tokens: list[mdt.Token], opcodes: frozenset[int]) -> list[list[mdt.Token]]:
    parts: list[list[mdt.Token]] = [[]]
    for t in tokens:
        parts[-1].append(t)
        if isinstance(t, mdt.ControlToken) and t.opcode in opcodes:
            parts.append([])
    return parts


def _ordered_commands(tokens: list[mdt.Token]) -> list[tuple]:
    """Return the commands that must be equal in both scripts. Jump targets are checked separately."""
    return [
        (t.opcode, t.args[:1] if t.opcode == JUMP_IF else t.args)
        for t in tokens if _is_effect(t) and t.opcode != WAIT
    ]


def _states(boxes: list[list[mdt.Token]], opcode: int) -> list[int | None]:
    """Return the last argument of `opcode` (color or speed) at the end of each box."""
    value = 0 if opcode == COLOR else None
    out = []
    for box in boxes:
        for t in box:
            if isinstance(t, mdt.ControlToken) and t.opcode == opcode:
                value = t.args[0]
        out.append(value)
    return out


def message_errors(old: list[mdt.Token], new: list[mdt.Token]) -> list[str]:
    """Compare a changed message with the original: effects, their order, and the color and speed at box ends."""
    old_turns, new_turns = _split_after(old, TURN_OPS), _split_after(new, TURN_OPS)
    if len(old_turns) != len(new_turns):
        return ["different number of turns"]
    old_boxes, new_boxes = [], []  # boxes that correspond to each other
    errors = []
    color = 0
    for n, (a, b) in enumerate(zip(old_turns, new_turns)):
        pages = [_split_after(x, frozenset({0x02})) for x in (a, b)]
        if len(pages[0]) == len(pages[1]):
            old_boxes += pages[0]
            new_boxes += pages[1]
        else:
            old_boxes.append(a)
            new_boxes.append(b)
            # The new text has more pages. The original page ends are still there, in their order.
            before, after = (_states([[mdt.ControlToken(COLOR, (color,))], *p], COLOR)[1:] for p in pages)
            rest = iter(after)
            if not all(c in rest for c in before):
                errors.append(f"color open at the end of a page in turn {n}")
        color = _color_after(a, color)
    if any(_ordered_commands(a) != _ordered_commands(b) for a, b in zip(old_boxes, new_boxes)):
        errors.append("different commands or order")
    if _states(old_boxes, COLOR) != _states(new_boxes, COLOR):
        errors.append("different color at the end of a box")
    if _states(old_boxes, SPEED) != _states(new_boxes, SPEED):
        errors.append("different text speed at the end of a box")
    return errors


def _same_target(old: list[mdt.Token], new: list[mdt.Token], x: int, y: int) -> bool:
    """Return whether offset `x` of `old` and offset `y` of `new` are the same place of the message."""

    def place(tokens: list[mdt.Token], offset: int) -> tuple:
        i = _offsets(tokens).index(offset)  # ValueError if it is inside a command
        turn = _split_after(tokens[:i], TURN_OPS)[-1]
        return _ordered_commands(tokens[i:]), any(isinstance(t, mdt.TextToken) for t in turn)

    if old == new:
        return x == y
    try:
        return place(old, x) == place(new, y)
    except ValueError:
        return False


def _layout_errors(old: list[mdt.Token], new: list[mdt.Token], widths: list[int], game: str) -> list[str]:
    """Check the layout of the boxes that changed, and that boxes with the same text did not change."""
    errors = list(wrap.validate_tokens(new, widths, original=old, label="layout").overflow_samples)
    for old_turn, new_turn in zip(_split_after(old, TURN_OPS), _split_after(new, TURN_OPS)):
        old_boxes, new_boxes = (wrap.split_boxes(x) for x in (old_turn, new_turn))
        if len(old_boxes) != len(new_boxes):
            end = new_boxes[-1][1]
            if end is None or end.opcode in wrap.AUTO_ADVANCE_OPCODES:
                errors.append("page break added to a box that continues without input")
            continue
        for (a, _), (b, _) in zip(old_boxes, new_boxes):
            a, b = ([t for t in x if isinstance(t, mdt.TextToken) or t.opcode != JUMP_IF] for x in (a, b))
            if a != b and _visible_text_ds(a, game) == _visible_text_ds(b, game):
                errors.append(f"box changed, but its text did not: {_visible_text_ds(b, game)!r}")
    return errors


def script_errors(
    old_raw: bytes, new_raw: bytes, scenario: dict, game: str | None = None, widths: list[int] | None = None
) -> list[str]:
    """Compare a ported script with the original and return a description of each fault.

    Checks every changed message (see message_errors), the targets of the jumps in
    the messages, and the header with its labels. With `game` and `widths`, it also
    checks the lines and pages of the text.
    """
    old_entries, old, old_labels = load_script(old_raw, scenario, game)
    new_entries, new, _ = load_script(new_raw, scenario, game)
    name = scenario["hd_file"]
    if len(old_entries) != len(new_entries) or len(old) != len(new):
        return [f"{name}: different header size"]
    errors = []
    for m, (a, b) in enumerate(zip(old, new)):
        if a == b:
            continue
        added = ADDED_SYSTEM_COMMANDS.get(m, []) if name == "sys_mes_u.mdt" else []
        errors += [f"{name}[{m}]: {e}" for e in message_errors(a, [t for t in b if t not in added])]
        if game and widths:
            errors += [f"{name}[{m}]: {e}" for e in _layout_errors(a, b, widths, wrap.normalize_game_key(game))]
        jumps = [[x[i].args for i in _local_jumps(x)] for x in (a, b)]
        if [j[0] for j in jumps[0]] != [j[0] for j in jumps[1]]:
            errors.append(f"{name}[{m}]: different jumps")
            continue
        for (_, x), (_, y) in zip(*jumps):
            if x & 1 != y & 1 or not _same_target(a, b, x & ~1, y & ~1):
                errors.append(f"{name}[{m}]: jump target {x} became {y}")
    for i, (x, y) in enumerate(zip(old_entries, new_entries)):
        if i in old_labels:
            m = x >> 16
            if m >= len(old):
                errors.append(f"{name}: label {i} is in message {m}, which does not exist")
            elif y >> 16 != m or not _same_target(old[m], new[m], x & 0xFFFF, y & 0xFFFF):
                errors.append(f"{name}: label {i} {x:#x} became {y:#x}")
        elif i >= len(old) and x != y:
            errors.append(f"{name}: unused entry {i} changed")
    return errors


def _alignment_pairs(scenario: dict) -> list[tuple[int, int]]:
    """Expand mapping_usa.json alignment rules into (ds_msg_index, hd_msg_index) pairs."""
    align = scenario["alignment"]
    if align["type"] == "1:1":
        return [(i, i) for i in range(scenario["ds_n_msg"])]
    pairs: list[tuple[int, int]] = []
    for rule in align["rules"]:
        d0, d1 = rule["ds_range"]
        h0, h1 = rule["hd_range"]
        if (d1 - d0) != (h1 - h0):
            raise ValueError(f"Alignment range length mismatch in {scenario['hd_file']}: {rule}")
        for offset in range(d1 - d0 + 1):
            pairs.append((d0 + offset, h0 + offset))
    return pairs


def transplant_scenario(
    ds_raw: bytes,
    hd_raw: bytes,
    scenario: dict,
    game_key: str,
    widths: list[int],
) -> ScenarioResult:
    """Port one scenario's HD .mdt text into its DS .mdt binary."""
    game = wrap.normalize_game_key(game_key)
    hd_file = scenario["hd_file"]
    align_type = scenario["alignment"]["type"]
    hd_mdt = mdt.parse(hd_raw, game)

    result = ScenarioResult(
        hd_file=hd_file,
        scenario_index=scenario["scenario_index"],
        ds_n_msg=scenario["ds_n_msg"],
        hd_n_msg=scenario["hd_n_msg"],
    )

    is_stale_tail = align_type == "stale_parent_offset_tail"
    is_gs1_sys_mes = game == "AA1" and hd_file == "sys_mes_u.mdt"
    stub_ds_idx = (
        scenario["alignment"].get("stub_ds_msg_index")
        if align_type == "inserted_ds_stub"
        else None
    )

    if is_stale_tail:
        valid_offsets, stale_tail, preamble, segments = _parse_stale_tail_ds(
            ds_raw, scenario["ds_n_msg"], scenario["hd_n_msg"], game
        )
        def get_seg(ds_idx: int) -> mdt.MessageSegment | None:
            return segments[ds_idx] if 0 <= ds_idx < len(segments) else None
    else:
        ds_mdt = mdt.parse(ds_raw, game)
        def get_seg(ds_idx: int) -> mdt.MessageSegment | None:
            return ds_mdt.get_segment_by_msg_index(ds_idx)

    if stub_ds_idx is not None:
        result.skipped_stub += 1
        result.diffs.append(
            MessageDiff(
                hd_file=hd_file,
                ds_msg_index=stub_ds_idx,
                hd_msg_index=-1,
                status="skipped_stub",
                note="4-byte DS stub (00000d00) preserved verbatim",
            )
        )

    pairs = _alignment_pairs(scenario)
    result.total_aligned = len(pairs)
    old_tokens: dict[int, list[mdt.Token]] = {}

    for ds_idx, hd_idx in pairs:
        seg = get_seg(ds_idx)
        if seg is None:
            result.jump_labels += 1
            continue

        if is_gs1_sys_mes and ds_idx in GS1_SYS_MES_SHIFT_INDICES:
            result.skipped_sys_mes_shift += 1
            result.diffs.append(
                MessageDiff(
                    hd_file=hd_file,
                    ds_msg_index=ds_idx,
                    hd_msg_index=hd_idx,
                    status="skipped_sys_mes_shift",
                    before_text=_visible_text_ds(seg.tokens, game),
                    note="GS1 sys_mes_u.mdt index 2..8 shifted in HD; kept DS verbatim",
                )
            )
            continue

        if (game, hd_file, ds_idx) in KEPT_MESSAGES:
            result.unchanged += 1
            continue

        hd_tokens = _read_button_icons(hd_mdt.get_tokens(hd_idx))
        before_text = _visible_text_ds(seg.tokens, game)
        try:
            if (game, hd_file, ds_idx) in HD_CORRECTIONS:
                hd_tokens = _correct_hd_text(hd_tokens, *HD_CORRECTIONS[game, hd_file, ds_idx])
            new_tokens, status, wstats = _transplant_message_tokens(
                seg.tokens, hd_tokens, game, widths, result.fallbacks_used
            )
        except ValueError as e:
            raise ValueError(f"{hd_file} message {ds_idx}: {e}") from e

        if status == "unchanged":
            result.unchanged += 1
        elif status == "skipped_unmapped":
            bad = _has_unmapped_hd_char(hd_tokens, game)
            result.skipped_unmapped += 1
            result.diffs.append(
                MessageDiff(
                    hd_file=hd_file,
                    ds_msg_index=ds_idx,
                    hd_msg_index=hd_idx,
                    status=status,
                    before_text=before_text,
                    note=f"Unmapped HD chars: {bad[:5]}",
                )
            )
        elif status == "skipped_structural":
            result.skipped_structural += 1
            result.diffs.append(
                MessageDiff(
                    hd_file=hd_file,
                    ds_msg_index=ds_idx,
                    hd_msg_index=hd_idx,
                    status=status,
                    before_text=before_text,
                    after_text=_visible_text_hd(hd_tokens),
                    note="Box/turn terminator mismatch; kept DS verbatim",
                )
            )
        elif status == "ported" and new_tokens is not None:
            if (game, hd_file, ds_idx) in ADDED_PAUSES:
                new_tokens = _add_pause(new_tokens, *ADDED_PAUSES[game, hd_file, ds_idx])
            try:
                _move_local_jumps(seg.tokens, new_tokens)
            except ValueError as e:
                raise ValueError(f"{hd_file} message {ds_idx}: {e}") from e
            old_tokens[ds_idx] = seg.tokens
            seg.tokens = new_tokens
            result.ported += 1
            result.modified_ds_indices.append(ds_idx)
            result.lines_wrapped += wstats.lines_wrapped
            result.page_breaks_inserted += wstats.page_breaks_inserted
            result.diffs.append(
                MessageDiff(
                    hd_file=hd_file,
                    ds_msg_index=ds_idx,
                    hd_msg_index=hd_idx,
                    status="ported",
                    before_text=before_text,
                    after_text=_visible_text_ds(new_tokens, game),
                    lines_wrapped=wstats.lines_wrapped,
                    page_breaks_inserted=wstats.page_breaks_inserted,
                )
            )

    if is_stale_tail:
        # The tail is a copy from the parent script. Only labels that this script uses need an update.
        entries = valid_offsets + stale_tail
        used = [i for i in label_references([seg.tokens for seg in segments]) if i >= len(segments)]
        for i in used:
            if entries[i] >> 16 >= len(segments):
                raise ValueError(f"{hd_file}: label {i} is in message {entries[i] >> 16}, which does not exist")
        _move_labels(entries, used, old_tokens, {i: segments[i].tokens for i in old_tokens})
        stale_tail = entries[len(segments):]
        result.patched_bytes = _encode_stale_tail_ds(
            valid_offsets, stale_tail, preamble, segments
        )
    else:
        starts = {seg.offset for seg in ds_mdt.segments}
        labels = [i for i, entry in enumerate(ds_mdt.offsets) if entry not in starts]
        _move_labels(ds_mdt.offsets, labels, old_tokens, {i: ds_mdt.get_tokens(i) for i in old_tokens})
        result.patched_bytes = mdt.encode(ds_mdt, recompute_offsets=True)

    return result
