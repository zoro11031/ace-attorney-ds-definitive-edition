# Release text

Text for the Romhack.ing pages and the GBAtemp thread. Upload only the files in `output/usa/patches`.

## Title

Phoenix Wright: Ace Attorney DS (USA), HD Trilogy script and gameplay options, beta 1

## Summary

Patches for the three US DS games that replace revised lines with the wording of the PC HD Trilogy. DS art and audio do not change. An Options screen on the title screen controls the added features.

## Description

These patches are for the US versions of Phoenix Wright: Ace Attorney, Justice for All, and Trials and Tribulations. There is one patch per game.

Text:

- Lines that were revised for the HD Trilogy use the revised wording, wrapped to fit the DS text box.
- Topics, locations, choices, and Court Record text also use the revised wording. Typos and wrong details that remained in the HD version are corrected.

Features:

- Press SELECT to read a backlog of the last 32 text boxes.
- You can save without quitting. In the original games, you return to the title screen after you save.
- During Examine, an icon shows when the cursor is over something to examine. A red check shows when it has already been examined.
- The Capcom logo at startup is skipped.

Options:

- Quality of Life (On, Off): turns the backlog, the Examine icons, and saving without quitting on or off.
- Text Speed (Normal, 1.5x, 2x, 3x, 4x, Instant): Normal is the original speed and the default. Scenes that advance on their own and location cards keep the original speed.
- Autoplay (On, Off): advances dialogue without a button press. Turning it on sets Text Speed to Normal. Off is the default.
- Hold B to Skip (All, Read): skips all text, or only text already read. Read is the default.
- Unlock All Episodes (Yes, No): No is the default.

## Installation

1. Find the CRC32 of your ROM and compare it with README.txt.
2. Apply the .bps file with Flips or RomPatcher.js, or the .xdelta file with Delta Patcher. The two files give the same result, so use only one.

The patches do not work with European or Japanese ROMs. No ROMs are included.

## Save files

Do not load a save that was made in the middle of a chapter with the original ROM or with another version of the patch. The save holds a position in the script, and the scripts have different lengths, so the game can freeze or skip text. Before you change the ROM, save at the end of a chapter. The list of unlocked episodes is not affected.

## Status

This is a beta. It was tested in the melonDS 1.1 core. In all three games, this covers the options, the backlog, the Examine icons, saving and loading, a cross-examination, and Game Over. The first episode was played to the end in Phoenix Wright: Ace Attorney and Justice for All. Most later chapters have not been played, and the patch has not been tested on a DS or 3DS. Make a backup of your save file first.

When you report a problem, include the game, the episode, the emulator or console, and a screenshot.
