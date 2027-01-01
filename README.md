# Ace Attorney DS: Definitive Edition

For years, playing the original *Ace Attorney* trilogy meant making a trade-off. You could play the Nintendo DS versions for the original pixel art and dual-screen gameplay, but you had to put up with typos, mistranslations, and even contradictions introduced by the localization. Or you could play the 2019 HD Trilogy for the cleaned-up script, at the cost of inferior redrawn art and losing the dual-screen features.

Now you don't have to choose. **Ace Attorney DS: Definitive Edition** is a set of patches for the US Nintendo DS versions of *Phoenix Wright: Ace Attorney*, *Justice for All*, and *Trials and Tribulations* that ports the revised HD Trilogy script back into the DS originals while keeping the pixel art, music, and dual-screen experience intact.

Even in the very first case, the original DS script has the judge turn to the prosecutor and ask about his "client" when he clearly means the witness.

<img src="docs/images/text-aa1.png" width="520" alt="Before: Mr. Payne... your client? After: Mr. Payne... Your witness?">

Roughly 3,000 text boxes are updated across the three games. On top of the script fixes, the patches add modern quality-of-life features the DS originals never had:

* Faster text speeds, from 1.5x all the way to instant
* Autoplay
* A backlog of the last 32 text boxes
* Saving anytime without getting kicked back to the title screen
* Examine icons showing what you can inspect and what you have already checked
* Holding B to skip any text, even lines you haven't read yet
* An option to unlock every episode right away

<img src="docs/images/options.png" width="256" alt="Options screen"> <img src="docs/images/backlog.png" width="256" alt="Backlog on the bottom screen">

You only need your own US DS ROMs to apply the patches. You do not need to own the HD Trilogy.

## Why keep the DS art?

The DS sprites were made to be seen as pixel art on a small screen, with gritty gradients and hard shadows that give faces and hair real depth. When the HD Trilogy redrew everything with smooth lines and flatter shading, a lot of that texture disappeared.

Manfred von Karma is the classic example. On DS, he looks genuinely menacing. In HD, his skin looks way too smooth for a 65-year-old, and his eyebrows look completely different. Iris is another big one: you can see individual strands of her hair on DS, whereas they blend into a solid block in HD.

Plenty of people love the HD look, and a lot of it comes down to which version you played first. If you prefer the original pixel art and want the cleaner script, these patches are for you.

## Install

1. Download the `.bps` file for your game from [Releases](../../releases).
2. Open [RomPatcher.js](https://www.marcrobledo.com/RomPatcher.js/) in your browser.
3. Select your ROM under "ROM file" and the `.bps` file under "Patch file".
4. Click "Apply patch" and save your new ROM.

Flips also works with the `.bps` files. If you use Delta Patcher, grab the `.xdelta` file instead.

If you run into a checksum error, your ROM is either a different region/revision or has already been modified. Your clean US ROMs should match these CRC32 checksums:

```
BE5FB8D8  Phoenix Wright: Ace Attorney
ED50C3E6  Justice for All
54505BD8  Trials and Tribulations
```

## Using an existing save

Saves from the unpatched DS games work here. Make a backup of your original save, then rename a copy to match your patched ROM.

Make sure to save at the end of a chapter before switching over. Save files track your exact position in the script, and those offsets shift in the new version. If you load a mid-chapter save, you will get a warning and the chapter will restart if you continue. The same thing can happen when updating to a newer version of the patch.

## Features

### Updated Script

The HD Trilogy cleaned up mistranslations, fixed typos, and rewrote awkward lines from the original DS releases. Every updated line has been re-wrapped to fit the DS text box cleanly, and a handful of typos that slipped into the HD release are fixed here too.

<img src="docs/images/text-jfa.png" width="520" alt="Before: it's hard to say she's not the culprit. After: it's hard not to say she's the culprit.">

<img src="docs/images/text-tt.png" width="520" alt="Before: The Union Jack is the name of the flag of England. After: The Union Jack is the name of the United Kingdom's flag.">

### Options Menu

A new Options button sits right on the title screen so you can toggle everything to your liking.

| Option | Default | Details |
| --- | --- | --- |
| Quality of Life | On | Toggles the backlog, examine icons, and saving without quitting |
| Text Speed | Normal | Normal, 1.5x, 2x, 3x, 4x, or Instant |
| Autoplay | Off | Advances dialogue automatically |
| Hold B to Skip | Read | Read skips only text you have seen before. All skips everything. |
| Unlock All Episodes | No | Opens every episode from the start |

### Backlog

Press SELECT during a case to review the last 32 text boxes. Scroll with the D-pad or stylus, and press B to close.

### Examine Icons

During investigations, a magnifying glass pops up whenever your cursor is over something you can inspect. Once you check it, the icon turns into a red checkmark so you never waste time re-examining the same spot.

<img src="docs/images/examine-new.png" width="256" alt="Magnifying glass next to the cursor"> <img src="docs/images/examine-done.png" width="256" alt="Red checkmark next to the cursor">

### Saving

Hit START to save your game and jump right back into playing, instead of getting bounced to the title screen like in the original releases.

### Faster Startup

The Capcom logo is skipped on boot.

## Testing

Version 1.0 was tested on a New Nintendo 2DS XL, an AYN Thor, and melonDS on PC. If you hit a bug, open an [issue](../../issues) with the game, episode, what you are playing on, and a screenshot.

## Building

You only need to build from source if you want to modify the patches. The build runs on Linux and requires Python 3 (`cryptography` and `Pillow`), `clang`, `lld`, and the Nimbus Sans font in `/usr/share/fonts/gsfonts/`. Since the build extracts the updated script directly from the PC HD Trilogy, you will need a copy of that as well.

Drop your US DS ROMs into `Phoenix-Wright-DS-USA/` and the HD Trilogy files into `Phoenix Wright Ace Attorney Trilogy/`. Expected file names are listed in `tools/mapping_usa.json`.

```sh
python3 tools/build_usa_roms.py      # writes the ROMs to output/usa
python3 tools/make_patches_usa.py    # writes the patches to output/usa/patches
```

To run the test suite, build the emulator first. This downloads the melonDS source and requires `git` and `g++`.

```sh
python3 tools/emu/build.py
python3 tools/run_tests.py
```

Check [docs/arm9_qol_spec.md](docs/arm9_qol_spec.md) for a breakdown of the game code changes.

---

Ace Attorney belongs to Capcom. This is an unofficial fan project with no affiliation with them.
