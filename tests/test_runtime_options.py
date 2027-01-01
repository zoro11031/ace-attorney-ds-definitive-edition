"""Runtime check of the Options screen, text pacing, skip, Autoplay, and backlog in the headless melonDS core."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = """
import struct, sys
sys.path[:0] = [{root!r}, {root!r} + "/tools"]
import arm9_patch, qol_hotspot
from tools.emu.devrom import ROOT, build
from tools.emu.ds import DS

import atexit, os
atexit.register(os.remove, sys.argv[2])  # the ROM copy
code = sys.argv[1]
spec = arm9_patch.SPECS[code]
ds = DS(build(code, sys.argv[2]))
base = spec.static_bss_end
play_se = spec.play_se_addr
state = lambda: tuple(ds.read(base, 7))
settings = lambda: state()[:3] + state()[5:]
cursor = lambda: ds.u8(spec.g_main_addr + 0x23)
def check(actual, expected): assert actual == expected, (actual, expected)

"""
OPTIONS = """
ds.run(100); check(ds.u32(spec.g_main_addr + 8) & 0xFF, 1)  # title screen, no logo
ds.run(600)
blank = ds.sav()
check((cursor(), state()), (0, (1, 0, 0, 0, 0, 1, 0)))
assert (247, 247, 247) in [c for _, c in ds.screen().crop((60, 275, 200, 298)).getcolors(65536)], "no Options plate"

# Buttons. Rows: Quality of Life, Text Speed, Autoplay, Hold B to Skip, Unlock All Episodes.
# state() is text_speed, extras_off, unlock_all, screen, row, skip_off, autoplay.
ds.press("DOWN"); check(cursor(), 2)
ds.trace_exec(play_se); ds.press("A"); check(state(), (1, 0, 0, 4, 0, 1, 0))  # button animation
check([e["r"][0] for e in ds.events()], [58]); ds.clear_hooks()  # the sound of New Game
def whole_screen(keys=""):  # the first frame with the last row has the complete top row too
    shots = []
    for frame in range(20):
        ds.run(1, keys if frame < 4 else ""); shots.append(ds.screen())
    row = lambda image, y: image.crop((0, y, 150, y + 26)).tobytes()
    first = next(image for image in shots if row(image, 296) == row(shots[-1], 296))
    check(row(first, 195) == row(shots[-1], 195), True)
whole_screen(); check(state(), (1, 0, 0, 1, 0, 1, 0))
assert (255, 150, 60) in [c for _, c in ds.screen().crop((150, 190, 235, 230)).getcolors(65536)], "no cursor frame"

# The labels on the screen have the words and the ink of tools/render_labels.py.
import render_labels
LABELS = {entry[0]: entry[1:] for entry in render_labels.LABELS}
def check_label(name, x, y):
    text, size, outlined, cells, centered = LABELS["LABEL_" + name]
    width, image = cells * 64, ds.screen()
    fill = [image.getpixel((x + i % width, 192 + y + i // width))
            for i, v in enumerate(render_labels.render(text, size, outlined, width, centered))
            if v == 3 and x + i % width < 256]
    ink = (lambda c: min(c) > 230) if outlined else (lambda c: sum(c) < 250)
    assert len(fill) > 10 and all(map(ink, fill)), f"{name} is not on the screen"
for row, (name, value) in enumerate((("ENHANCED", "ON"), ("SPEED", "NORMAL"), ("AUTOPLAY", "OFF"),
                                     ("SKIP", "READ"), ("UNLOCK", "NO"))):
    check_label(name, 0, 3 + 26 * row)
    check_label(value, 158, 3 + 26 * row)
check_label("ABOUT_ENHANCED", 0, 134)

ds.press("DOWN"); ds.press("LEFT"); check(state(), (2, 0, 0, 1, 1, 1, 0))
ds.press("DOWN"); ds.press("A"); check(state(), (1, 0, 0, 1, 2, 1, 1))  # Autoplay sets the speed to Normal
ds.press("DOWN"); ds.press("A"); check(state(), (1, 0, 0, 1, 3, 0, 1))
ds.press("DOWN"); ds.press("A"); check(state(), (1, 0, 0, 2, 4, 0, 1))  # warning, No selected
whole_screen("A"); check(state(), (1, 0, 0, 1, 4, 0, 1))  # the warning closes
ds.press("RIGHT"); ds.press("LEFT"); ds.press("A"); check(state(), (1, 0, 1, 1, 4, 0, 1))
ds.press("A"); check(state(), (1, 0, 0, 1, 4, 0, 1))  # no warning for No
ds.press("A"); ds.tap(70, 140); check(state(), (1, 0, 1, 1, 4, 0, 1))
ds.press("DOWN"); ds.press("A"); check(state(), (1, 1, 1, 1, 0, 0, 1))
ds.press("DOWN"); ds.press("RIGHT"); check(state(), (3, 1, 1, 1, 1, 0, 1))  # the rows are independent
order = []
for key in ["RIGHT"] * 6 + ["LEFT"] * 6: ds.press(key); order.append(state()[0])
check(order, [0, 4, 5, 2, 1, 3, 1, 2, 5, 4, 0, 3])
ds.press("B", after=60); check(state()[3], 0)

# Only the settings record changes in the save file, and it is read at the next start.
sav = ds.sav()
check([i for i in range(len(sav)) if sav[i] != blank[i]], list(range(0x70, 0x78)))
ds.press("DOWN"); check(cursor(), 0)
ds.press("A", after=200)
check(ds.u32(spec.shadow_oam_main_addr + 102 * 8) & 0x300, 0x200)  # Options OBJs hidden
# The scenes use OBJ tiles and palettes that are loaded before the title menu.
objs = lambda ds: (ds.read(0x06400000, 0x4000), ds.read(0x05000200, 0x200))
original = DS(ROOT / spec.rom_path); original.run(900); original.press("A", after=200)
check(objs(ds) == objs(original), True); del original
ds = DS(sys.argv[2], sav)
ds.run(700); check(settings(), (3, 1, 1, 0, 1))

# Card errors. A fake function returns a fixed result; writing the old code restores the real one.
lock, unlock, _, write = spec.card_fns
MOV_R0_0, MVN_R0_0, BX_LR = 0xE3A00000, 0xE3E00000, 0xE12FFF1E
def fake(function, instruction):
    old = ds.read(function, 8)
    ds.write(function, struct.pack("<2I", instruction, BX_LR))
    return lambda: ds.write(function, old)
def leave_options():  # returns with the screen still in the saving state
    ds.press("SELECT", after=60); ds.press("DOWN"); ds.press("RIGHT")
    ds.press("B", after=0)
changed = lambda: ds.u8(base + 15)

ds = DS(sys.argv[2], sav); ds.run(60)  # after the game reads its own header, before the settings
restore = fake(lock, MOV_R0_0); ds.trace_exec(unlock)
ds.run(700); check((settings(), ds.events()), ((1, 0, 0, 1, 0), []))  # no lock: defaults, and no unlock
leave_options(); ds.run(60); check((state()[3], changed()), (3, 1))  # still waiting for the lock
restore(); ds.run(60); check((state()[3], changed(), ds.sav()[0x74], len(ds.events())), (0, 0, 3, 1))

saved = ds.sav()
restore = fake(write, MVN_R0_0)
leave_options(); ds.run(60); check((state()[3], changed(), ds.sav() == saved, len(ds.events())), (0, 1, True, 1))
restore = (restore(), fake(lock, MOV_R0_0))[1]
ds.press("SELECT", after=60); ds.press("B", after=200)  # the lock never succeeds, and Back still works
check((state()[3], changed(), ds.events()), (0, 1, []))
restore(); ds.press("SELECT", after=60); ds.press("B", after=60)  # no new change: the kept one is saved
check((state()[3], changed(), ds.sav()[0x74], len(ds.events())), (0, 0, 0, 1))

ds = DS(sys.argv[2], sav); ds.run(700)

# Touch
ds.tap(128, 96, after=40); check(state()[3:5], (1, 0))
ds.tap(186, 16); check(settings(), (3, 0, 1, 0, 1))  # plate
ds.tap(240, 43); check(settings(), (0, 0, 1, 0, 1))  # right arrow
ds.tap(140, 43); check(settings(), (3, 0, 1, 0, 1))  # left arrow
ds.tap(186, 70); ds.tap(186, 97); check(settings(), (3, 0, 1, 1, 0))
ds.tap(186, 124); ds.tap(186, 124); check(state()[2:4], (0, 2))
ds.tap(180, 140); check(state()[2:4], (0, 1))  # No
ds.tap(30, 180, after=60); check(state()[3], 0)

# Episode count: pressing Right on the episode select screen
title = ds.state()
def episode_screens(extras_off, unlock_all):
    ds.load_state(title); ds.write(base + 1, bytes([extras_off, unlock_all]))
    ds.press("UP"); check(cursor(), 0)
    ds.press("A", after=200); first = ds.screen()
    ds.press("RIGHT", after=100)
    return first.tobytes() != ds.screen().tobytes()
check([episode_screens(*s) for s in ((0, 1), (1, 1), (0, 0))], [True, True, False])

"""
START = """
ds.run(260)
title = ds.state()
# Start the first episode.
def start(text_speed=0, skip_off=0):
    ds.load_state(title)
    ds.write(base, bytes([text_speed, 0, 0, 0, 0, skip_off, 0]))
    ds.press("A", after=200); ds.press("A", after=0)
def frames(count, *addresses, keys=""):
    ds.trace_exec(*addresses); ds.run(count, keys)
    events = ds.events(); ds.clear_hooks()
    return events
"""
PACING = START + """
# Boxes that advance on their own (opcode 0x2E) keep the original timing at every text speed.
paces = []
for speed in (1, 5, 2):
    start(speed)
    events = [e["frame"] for e in frames(1500, ds.u32(spec.opcode_table_addr + 0x2E * 4))]
    paces.append([f - events[0] for f in events])
assert len(paces[0]) > 1 and paces[0] == paces[1] == paces[2], paces

# The assembly stubs call C code with an aligned stack.
syms = arm9_patch.compile_itcm_payload(spec)[1]
calls = {syms["qol_text_speed"], syms["qol_vblank"]}
start(); check({(e["pc"], e["r"][13] % 8) for e in frames(1500, *calls)}, {(pc, 0) for pc in calls})

# A box that waits for a button: how many frames until the wait at its end?
message = qol_hotspot.GAMES[code][5]
def until_wait(keys="", poke=None):
    for n in range(3000):
        if poke: ds.write(message + poke[0], bytes([poke[1]]))  # the script sets these bytes again
        if frames(1, spec.page_wait_addr, keys=keys): return n
    raise AssertionError("no text box waited for a button")
start()
for _ in range(600):  # hold B to reach the first one
    if frames(10, spec.page_wait_addr, keys="B"): break
ds.run(30); until_wait()
ds.press("A", after=8); box = ds.state()  # past the commands that start the next box
def typing(speed, keys="", poke=None):
    ds.load_state(box); ds.write(base, bytes([speed]))
    return until_wait(keys, poke)
# Normal, 1.5x, 2x, 3x, 4x, Instant: each is faster than the one before.
times = [typing(speed) for speed in (1, 3, 0, 4, 5, 2)]
assert all(a > b for a, b in zip(times, times[1:])), times
# Typewriter text (date and location cards, sound 2 at +0x33) keeps the original speed.
card = typing(2, poke=(0x33, 2))
assert card > (times[0] + times[-1]) // 2, (card, times)  # the script sets the sound within a frame
# Some scenes set 1 in the high nibble at +0x72, which blocks B. Hold B to Skip: All lifts that.
skipped = typing(1, "B", poke=(0x72, 0x10))
assert skipped <= times[-1], (skipped, times)

"""
ADVANCE = START + """
# Boxes that wait for a button: count the page sounds.
pages = lambda count, keys="": sum(e["r"][0] == 47 for e in frames(count, play_se, keys=keys))
start(skip_off=1)
for _ in range(40):
    if frames(200, spec.page_wait_addr): break
check((pages(300), pages(300, "B")), (0, 0))  # unread text waits, and Read does not skip it
ds.write(base + 6, bytes([1])); assert pages(900) > 1, "Autoplay did not advance"
# The same box twice in a row: it waits the full time again.
script = qol_hotspot.GAMES[code][5] + 0x0C
def until_box():
    for _ in range(900):
        if frames(1, spec.page_wait_addr): return ds.u32(script)
    raise AssertionError("no text box waited for a button")
box = until_box()
def stays():
    for n in range(300):
        if ds.u32(script) != box: return n
        ds.run(1)
stays(); ds.write(script, box.to_bytes(4, "little")); again = stays(); assert 80 < again < 100, again
# Closing the Court Record starts the wait again. The second game has a choice before the first
# box that lets the player open it.
if code != "A2GE":
    ds.write(script, box.to_bytes(4, "little")); ds.run(20); ds.press("R", after=200)
    check(ds.u8(spec.g_main_addr + 8), 7)
    ds.press("B", after=0); again = stays(); assert 80 < again < 150, again
start()
assert any(pages(300, "B") > 1 for _ in range(20)), "B did not skip unread text"

"""
BACKLOG = START + """
start()
# Select opens the backlog, and closing it restores the screen.
OPEN = 0x00010100  # DISPCNT of the backlog screen
def shown(key):
    while ds.u16(spec.g_main_addr + 70): ds.run(10)  # Select is ignored during a screen fade
    ds.press(key, after=30)
    return ds.u32(0x04000000) == OPEN
for _ in range(60): ds.run(16, "B"); ds.press("A", after=4)
ds.run(120)
# The text pixels of the two-line box on the top screen, and of the newest backlog entry.
def bright(box):
    mask = ds.screen().crop(box).point(lambda v: 255 if v > 180 else 0).convert("L").point(lambda v: 255 if v > 60 else 0)
    return mask.crop(mask.getbbox()) if mask.getbbox() else mask
for _ in range(40):
    if frames(200, spec.page_wait_addr):  # the text of this box is complete
        ds.run(10); said = bright((4, 131, 236, 189))
        if said.height > 20: break
    ds.press("A", after=4)
assert said.height > 20, "no two-line text box"
saved = lambda: (ds.read(0x06000000, 0x7000), ds.read(0x05000000, 96), ds.u32(0x04000000), ds.u16(0x04000008))
before = saved()
def white_frame(key):  # a white bottom screen while the backlog opens or closes
    found = False
    for frame in range(30):
        ds.run(1, key if frame < 4 else "")
        found |= ds.screen().crop((0, 192, 256, 384)).getextrema() == ((255, 255),) * 3
    return found
while ds.u16(spec.g_main_addr + 70): ds.run(10)
check([(white_frame(key), ds.u32(0x04000000) == OPEN) for key in ("SELECT", "B")], [(False, True), (False, False)])
check(shown("SELECT"), True)
newest = ds.screen()
log = bright((0, 216, 247, 360))  # the list
entry = log.crop((0, log.height - said.height, log.width, log.height))
entry = entry.crop(entry.getbbox())
def lines(image):  # each line without its indent, because the game centers some boxes
    rows = [image.crop((0, y, image.width, y + 16)) for y in range(0, image.height, 16)]
    return [(row.size, row.tobytes()) for row in (row.crop(row.getbbox()) for row in rows)]
check(lines(entry) == lines(said), True)
ds.press("UP"); oldest = ds.screen()
assert newest.tobytes() != oldest.tobytes(), "the backlog did not scroll"
def images(key):  # the different images of the bottom screen while it scrolls one row
    seen = []
    for frame in range(12):
        ds.run(1, key if frame < 4 else "")
        image = ds.screen().crop((0, 192, 256, 384)).tobytes()
        if image not in seen: seen.append(image)
    return len(seen)
check([images(key) for key in ("DOWN", "UP", "DOWN", "UP")], [2] * 4)  # no partly drawn frame
offsets = spec.shadow_dispcnt_main_addr - 0x48  # the game's copies of BG0HOFS and BG0VOFS
kept = ds.read(offsets, 4); ds.write(offsets, bytes([3, 0, 5, 0]))
ds.watch(0x04000010, 4)
check([shown(key) for key in ("LEFT", "DOWN", "B")], [True, True, False])
check([e["val"] for e in ds.events() if e["pc"] < 0x02000000], [3, 5])
ds.clear_hooks(); ds.write(offsets, kept); ds.run(2)
check(saved() == before, True)  # VRAM, palettes, and registers are restored
check(shown("SELECT"), True); ds.tap(30, 180); check(ds.u32(0x04000000) == OPEN, False)
ds.write(base + 1, bytes([1])); check(shown("SELECT"), False)
"""

CHOICES = START + """
# Answer each choice until a cross-examination statement. Autoplay waits at both.
# The answers of the third game do not reach a cross-examination, so it checks the choice.
ANSWERS = {"AGYE": [1, 2, 1, 0, 0], "A2GE": [0, 1], "YG3E": []}[code]
choice = [ds.u32(spec.opcode_table_addr + op * 4) for op in (0x08, 0x09)]
message = qol_hotspot.GAMES[code][5]
cursor_in_script = lambda: ds.u32(message + 0x0C)
cross = lambda: ds.u8(spec.g_main_addr + 8) == 6
def advance():  # B skips the text, until a choice or a cross-examination
    for _ in range(1500):
        reached = frames(10, *choice, keys="B"); ds.press("A", after=4)
        if reached or cross(): return
    raise AssertionError("no choice and no cross-examination")
def stays(frame_count):
    ds.write(base + 6, bytes([1])); ds.run(frame_count)
    at = cursor_in_script(); ds.run(400)
    check(cursor_in_script(), at)
    ds.write(base + 6, bytes([0]))
ds.write(base, bytes([2, 0, 0, 0, 0, 0, 0])); ds.press("A", after=200); ds.press("A", after=0)
advance(); ds.run(60); assert not cross()
stays(300)
for n, answer in enumerate(ANSWERS):
    for _ in range(answer): ds.press("DOWN", after=8)
    ds.press("A", after=60); advance(); ds.run(60)
    check(cross(), n == len(ANSWERS) - 1)
if ANSWERS:
    start_at = cursor_in_script()
    stays(600)
    assert cursor_in_script() != start_at, "Autoplay did not advance to the first statement"
    at = cursor_in_script(); ds.press("A", after=200)
    assert cursor_in_script() != at, "A did not advance the statement"
"""
EXAMINE = START + """
# Examine, at the first investigation with something to find: a magnifying glass over
# something to examine, and a check mark after it was examined.
import render_icons
handler, cursor_at = qol_hotspot.GAMES[code][0], qol_hotspot.GAMES[code][4]
ds.load_state(title); ds.write(base, bytes([2, 0, 1, 0, 0, 0, 0]))  # Instant, all episodes, B skips all
ds.press("A", after=200)
for _ in range(2 if code == "AGYE" else 1): ds.press("RIGHT", after=100)  # episode 3 in AGYE, else 2
ds.press("A", after=60)
for _ in range(600):
    ds.trace_exec(handler); ds.run(16, "B"); ds.press("A", after=4)
    reached = ds.events(); ds.clear_hooks()
    if reached: break
ds.run(180)  # the screen slides in; touches are ignored until then
# B closes the backlog, and Examine stays open.
ds.press("SELECT", after=30); check(ds.u32(0x04000000), 0x00010100)
ds.press("B", after=90); ds.trace_exec(handler); ds.run(4)
assert ds.events(), "B left Examine"
ds.clear_hooks()
oam = lambda: struct.unpack("<3H", ds.read(0x07000000, 6))
visible = lambda: oam()[0] & 0x300 != 0x200
def point(x, y):  # touch moves the cursor there; is there an icon?
    if ds.read(cursor_at, 4) != struct.pack("<2H", x, y):  # a second touch would examine it
        ds.tap(x, y, after=30)
    return visible()
def check_icon(x, y, name):
    assert point(x, y), f"no icon at {(x, y)}"
    left, top = (x + 9 if x <= 230 else x - 25), (y - 25 if y >= 42 else y + 9)
    check(oam(), (top, left | 0x4000, 508 | 15 << 12))
    tiles = struct.pack("<32I", *render_icons.tiles(render_icons.ICONS[name]))
    check(ds.read(0x06400000 + 508 * 32, 128), tiles)
spot = empty = None
for at in ((x, y) for y in range(24, 150, 24) for x in range(16, 250, 24)):
    if point(*at): spot = spot or at
    else: empty = empty or at
    if spot and empty: break
assert spot and empty, "no spot with an icon, or an icon everywhere"
check_icon(*spot, "ICON_EXAMINE")
ds.press("A", after=30); check(visible(), False)  # its message
for _ in range(100):  # the cursor returns to the center when the message ends
    if ds.read(cursor_at, 4) != struct.pack("<2H", *spot): break
    ds.press("A", after=30)
ds.run(180)
check_icon(*spot, "ICON_CHECK")
ds.write(base + 1, bytes([1])); ds.run(4); check(visible(), False)
"""
SAVE = """
record = list(b"QOL") + [1, 3, 0, 0]  # settings: text speed 1.5x
checksum = 0x5A
for value in record: checksum = (checksum * 3 + value) & 0xFF
blank = ds.sav()
ds = DS(sys.argv[2], blank[:0x70] + bytes(record + [checksum]) + blank[0x78:])
""" + START + """
MODE = spec.g_main_addr + 8  # 1 title, 3 trial, 10 save prompt
text = lambda: ds.screen().crop((0, 128, 236, 192)).tobytes()
panel = lambda: ds.screen().crop((184, 192, 256, 222)).tobytes()  # Court Record button

def open_prompt():
    # START is ignored on some screens, such as location cards.
    for _ in range(30):
        for _ in range(12): ds.run(16, "B"); ds.press("A", after=6)
        ds.run(150); before = text(), panel()
        ds.press("START", after=116)
        if ds.u8(MODE) == 10: return before
    raise AssertionError("START did not open the save prompt")

def save():
    ds.press("LEFT"); ds.press("A", after=450)
ANSWER = spec.g_main_addr + 0x23  # 0 Yes, 1 No

# Quality of Life on: each save asks about the title screen. No returns to the scene, and the
# dialogue continues. The second save checks that the prompt starts with the first question again.
start()
saves = [ds.sav()]
check(list(saves[0][0x70:0x77]), record)
for _ in range(2):
    before = open_prompt(); prompt = ds.state()
    save()
    check((ds.u8(MODE), ds.u8(ANSWER)), (10, 1))  # "Return to title screen?", No selected
    question = ds.state(); saves.append(ds.sav())
    ds.press("A", after=250)
    check((ds.u8(MODE), (text(), panel()) == before), (3, True))
    ds.press("A", after=150); assert text() != before[0], "the dialogue did not advance"
assert len(set(sav[0x80:] for sav in saves)) == 3, "a save did not change the save slot"
check(saves[2][0x70:0x78], saves[0][0x70:0x78])  # the settings record

# Yes goes to the title screen and does not save again.
ds.load_state(question); ds.press("LEFT"); ds.press("A", after=250)
check((ds.u8(MODE), ds.sav() == saves[2]), (1, True))

# Off: saving goes to the title screen without the second question.
ds.load_state(prompt); ds.write(base + 1, bytes([1]))
save(); check(ds.u8(MODE), 1)

# Continue loads the place of the second save.
ds = DS(sys.argv[2], saves[2])
ds.run(260); check(ds.u8(base), 3)  # the settings are still read
ds.press("A", after=250); ds.press("A", after=400)
check(text() == before[0], True)

# The same save with the tag of other scripts: a warning. Cancel returns to the title menu,
# and Continue starts the chapter from its beginning.
import qol_save
_, tag_at, table = qol_save.SLOTS[code][:3]
sav = bytearray(saves[2]); slot = None
for start_at in (ds.u32(table), ds.u32(table + 4)):
    checksum, tag = (struct.unpack_from("<I", sav, start_at + i)[0] for i in (0, tag_at))
    if 0 < tag < 0xFFFFFFFF: slot = start_at
assert slot is not None, "the save has no script tag"
checksum, tag = (struct.unpack_from("<I", sav, slot + i)[0] for i in (0, tag_at))
struct.pack_into("<I", sav, slot, (checksum - tag + (tag ^ 1)) & 0xFFFFFFFF)
struct.pack_into("<I", sav, slot + tag_at, tag ^ 1)
ds = DS(sys.argv[2], bytes(sav))
SCREEN_VERSION = 6
ds.run(260); ds.press("A", after=60); check(ds.u8(base + 3), SCREEN_VERSION)
ds.press("A", after=60); check((ds.u8(base + 3), ds.u8(MODE)), (0, 1))
ds.press("A", after=60); ds.press("LEFT", after=10); ds.press("A", after=250); ds.press("A", after=400)
check((ds.u8(MODE), text() != before[0]), (3, True))
"""


@unittest.skipUnless((ROOT / "output/emu/libdsharness.so").exists(), "run tools/emu/build.py first")
class _RuntimeTest(unittest.TestCase):
    def play(self, script: str) -> None:
        with tempfile.TemporaryDirectory() as td:
            procs = {
                code: subprocess.Popen(
                    [sys.executable, "-c", SCRIPT.format(root=str(ROOT)) + script, code, f"{td}/{code}.nds"],
                    stderr=subprocess.PIPE, text=True)
                for code in ("AGYE", "A2GE", "YG3E")
            }
            try:
                for code, proc in procs.items():
                    with self.subTest(game=code):
                        err = proc.communicate(timeout=300)[1]
                        self.assertEqual(proc.returncode, 0, err)
            finally:
                for proc in procs.values():
                    proc.kill(); proc.wait()


# Separate classes, so that tools/run_tests.py runs them at the same time.
class TestOptionsRuntime(_RuntimeTest):
    def test_options(self) -> None:
        self.play(OPTIONS)


class TestPacingRuntime(_RuntimeTest):
    def test_pacing(self) -> None:
        self.play(PACING)


class TestAdvanceRuntime(_RuntimeTest):
    def test_skip_and_autoplay(self) -> None:
        self.play(ADVANCE)


class TestBacklogRuntime(_RuntimeTest):
    def test_backlog(self) -> None:
        self.play(BACKLOG)


class TestExamineRuntime(_RuntimeTest):
    def test_examine_icons(self) -> None:
        self.play(EXAMINE)


class TestAutoplayStopsRuntime(_RuntimeTest):
    def test_choice_and_statement(self) -> None:
        self.play(CHOICES)


class TestSaveRuntime(_RuntimeTest):
    def test_save_and_continue(self) -> None:
        self.play(SAVE)


if __name__ == "__main__":
    unittest.main()
