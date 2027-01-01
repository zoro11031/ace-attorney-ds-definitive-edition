# Ace Attorney DS: Definitive Edition

At the end of the first case in Phoenix Wright: Ace Attorney on DS, the judge turns to the prosecutor and asks about his "client". He means the witness.

<img src="docs/images/text-aa1.png" width="520" alt="Before: Mr. Payne... your client? After: Mr. Payne... Your witness?">

The HD Trilogy corrected that line and many others, and redrew all of the art. These patches put the corrected script into the DS versions of Phoenix Wright: Ace Attorney, Justice for All, and Trials and Tribulations, with the original sprites and music. About 3,000 text boxes change across the three games.

The patches also add things the DS games never had:

- Faster text, from 1.5x to instant
- Autoplay
- A backlog of the last 32 text boxes
- Saving without going back to the title screen
- Icons that mark what you can examine and what you have already checked
- Holding B to skip any text, including lines you haven't read
- An option to unlock every episode

<img src="docs/images/options.png" width="256" alt="Options screen"> <img src="docs/images/backlog.png" width="256" alt="Backlog on the bottom screen">

You need your own US ROMs. You don't need the HD Trilogy.

## Why keep the DS art?

The DS sprites were made to be seen as pixels on a small screen. Fans who prefer them point to the shading: the rough gradients and hard shadows add depth to faces and hair. The 2019 HD Trilogy redrew the sprites with smooth lines and flatter color, and to some players they look glossy or traced.

Manfred von Karma is the usual example. On DS he is menacing. In HD his face is too smooth for a man of 65, and his eyebrows get their own complaints. Iris comes up too, because the strands of her hair are easy to see on DS and blend together in HD.

Plenty of players prefer the HD art, and it often depends on which version they played first. These patches are for people who like the DS art and want the newer script.

## Install

1. Download the `.bps` file for your game from [Releases](../../releases).
2. Open [RomPatcher.js](https://www.marcrobledo.com/RomPatcher.js/) in your browser.
3. Choose your ROM under "ROM file" and the `.bps` file under "Patch file".
4. Click "Apply patch" and save the new ROM.

Flips also works with the `.bps` files. If you use Delta Patcher, download the `.xdelta` file instead.

If you get a checksum error, your ROM is a different version or has already been modified. These are the CRC32 checksums of the correct ROMs:

```
BE5FB8D8  Phoenix Wright: Ace Attorney
ED50C3E6  Justice for All
54505BD8  Trials and Tribulations
```

## Using an existing save

Saves from the original games work. Rename the save file to match the patched ROM, and keep a copy of the original.

Save at the end of a chapter before you switch. A save stores your position in the script, and that position is different in the new script. If you load a save from the middle of a chapter, you get a warning, and the chapter restarts if you continue. This can also happen when you update to a later version of the patch.

## Features

### Script

The HD Trilogy fixed mistranslations and typos from the DS releases and reworded some lines. The new lines are wrapped again to fit the DS text box. A few typos that are still in the HD version are fixed too.

<img src="docs/images/text-jfa.png" width="520" alt="Before: it's hard to say she's not the culprit. After: it's hard not to say she's the culprit.">

<img src="docs/images/text-tt.png" width="520" alt="Before: The Union Jack is the name of the flag of England. After: The Union Jack is the name of the United Kingdom's flag.">

### Options

There is an Options button on the title screen.

| Option | Default | Details |
|---|---|---|
| Quality of Life | On | Backlog, Examine icons, and saving without quitting |
| Text Speed | Normal | Normal, 1.5x, 2x, 3x, 4x, or Instant |
| Autoplay | Off | Dialogue advances without a button press |
| Hold B to Skip | Read | Read skips only text you have read, as in the original games. All skips everything. |
| Unlock All Episodes | No | Every episode is open from the start |

### Backlog

Press SELECT to reread the last 32 text boxes. Scroll with the D-pad or the stylus, and press B to close it.

### Examine icons

When you examine a scene, a magnifying glass appears if there is something under the cursor. It changes to a red check once you have looked at it.

<img src="docs/images/examine-new.png" width="256" alt="Magnifying glass next to the cursor"> <img src="docs/images/examine-done.png" width="256" alt="Red check next to the cursor">

### Saving

You can save with START and keep playing. In the original games, you go back to the title screen.

### Startup

The Capcom logo is skipped.

## Testing

Version 1.0 was tested in melonDS. It hasn't been tried on a real DS or 3DS. If you find a problem, open an [issue](../../issues) with the game, the episode, what you played it on, and a screenshot.

## Building

You only need this to change the patches. The build runs on Linux and needs Python 3 with `cryptography` and `Pillow`, `clang`, `lld`, and the Nimbus Sans font in `/usr/share/fonts/gsfonts/`. It reads the new script from the PC HD Trilogy, so you need that too.

Put the ROMs in `Phoenix-Wright-DS-USA/` and the HD Trilogy in `Phoenix Wright Ace Attorney Trilogy/`. The expected file names are in `tools/mapping_usa.json`.

```sh
python3 tools/build_usa_roms.py      # writes the ROMs to output/usa
python3 tools/make_patches_usa.py    # writes the patches to output/usa/patches
```

To run the tests, build the emulator first. This downloads the melonDS source and needs `git` and `g++`.

```sh
python3 tools/emu/build.py
python3 tools/run_tests.py
```

[docs/arm9_qol_spec.md](docs/arm9_qol_spec.md) describes the changes to the game code.

---

Ace Attorney belongs to Capcom. This is a fan project with no connection to them.
