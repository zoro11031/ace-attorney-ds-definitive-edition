# USA `data.bin` Graphic-Text Specification (`AGYE`, `A2GE`, `YG3E`)

This document describes the reverse-engineered layout of `data.bin` (NitroFS FAT file 0), its embedded graphic-text UI assets, its bitmap font glyph tables, and the ARM9 offset/size constraints across the three USA Nintendo DS Ace Attorney ROMs.

## 1. Outer `data.bin` Structure

### `AGYE` (Phoenix Wright: Ace Attorney USA) — 49,727,656 bytes (`0x2F6C8A8`)
`AGYE` begins with 8 self-describing sub-archives (`<u32 count>` followed by `count` pairs of `<u32 rel_off, u32 size>`), followed at `0x1A77D1C` by the common raw/LZ10 asset tail:

| Region | Offset | Entries | Compression | Uncomp. Entry Size |
| --- | --- | ---: | --- | --- |
| `sub0` | `0x0000000` | 450 | BIOS RLE (`0x30`) | `0x5020` |
| `sub1` | `0x01BD418` | 329 | BIOS RLE (`0x30`) | `0x6020` |
| `sub2` | `0x028D93C` | 1,420 | LZ10 (`0x10`) | `0x6020` |
| `sub3` | `0x18187B8` | 270 | LZ10 (`0x10`) | `0x6020` |
| `sub4` | `0x1A632E0` | 498 | BIOS RLE (`0x30`) | `0x1800` |
| `sub5` | `0x1A715D4` | 22 | BIOS RLE (`0x30`) | `0x1800` |
| `sub6` | `0x1A725DC` | 61 | BIOS RLE (`0x30`) | `0x1800` |
| `sub7` | `0x1A74F24` | 51 | BIOS RLE (`0x30`) | `0x1800` |
| Asset tail | `0x1A77D1C` | — | Mixed LZ10 (`0x10`) & raw | Varies |

`arm9.bin` hardcodes the base offsets of `sub1`..`sub7` (`0xC097C..0xC09FC`) and the tail start `0x1A77D1C` (7 literal-pool sites: `0x1A5C8`, `0x26FE8`, `0x48188`, `0x48C68`, `0x48EC8`, `0x4AF6C`, `0x4D158`).

### `A2GE` (Justice for All USA) — 15,705,200 bytes (`0xEFA470`)
Begins directly with the asset tail at offset `0x0000000` (first LZ10 entry uncomp size `0xC200`, comp size `0x4495`, referenced in `arm9.bin` at `0x1A1F0`, `0x27A84`, `0x446B4`, `0x45174`, `0x453C4`, `0x4745C`).

### `YG3E` (Trials and Tribulations USA) — 17,285,628 bytes (`0x107C1FC`)
Begins directly with the asset tail at offset `0x0000000` (first LZ10 entry uncomp size `0xC200`, comp size `0x3684`, referenced in `arm9.bin` at `0xA4440`, `0xA4444`).

## 2. ARM9 Hardcoded Pointer Constraint

Across all three ROMs, `arm9.bin` stores hardcoded `(offset, size)` pointers directly into `data.bin` for both standalone assets and UI sub-archive base offsets:

- **`ba` and `sel` (`0x020403` bundles)**: Uncompressed fixed-stride (`0x8B4` bytes) arrays. Safe to replace strictly in-place with zero `arm9.bin` updates.
- **`note`, `nolb`, and `cho` (`<u32 count>` LZ10 sub-archives)**: `arm9.bin` hardcodes the archive base offset (and in `AGYE`/`A2GE`, also `base + 4` for the entry table). Replacing entries while keeping the repacked archive `<=` its original span (zero-padded to exact original span) requires zero `arm9.bin` updates. If an archive ever exceeds its original span, all listed `arm9.bin` pointer sites must be updated and the archive relocated. `tools/gfx_data.py:patch_data_bin()` enforces this check and reports required sites in `stats["arm9_updates_required"]`.

## 3. UI Graphic-Text Table Map

| Game | Table | JP Offset | EN Offset | Count (JP / EN) | Format | Palette Offset | `arm9.bin` Refs |
| --- | --- | --- | --- | ---: | --- | --- | --- |
| `AGYE` | `note` | `0x1AB13D4` | `0x1AE2EA4` | 177 / 177 | Sub-archive, LZ10 `0x1000` | `0x1AB13B4` | `0x30C44`/`0x30C3C`, `0x30C40`/`0x30C38` |
| `AGYE` | `nolb` | `0x1B0B10C` | `0x1B14878` | 143 / 143 | Sub-archive, LZ10 `0x0400` | `0x1B0B0EC` | `0x30C60`/`0x30C58`, `0x30C5C`/`0x30C50` |
| `AGYE` | `cho` | `0x25CF5E4` | `0x263BF4C` | 347 / 351 | Sub-archive, LZ10 `0x10B4` | Inline (`+0x1014`) | `0x3AA68`, `0x3AA60` |
| `AGYE` | `ba` | `0x26A23C8` | `0x26B1778` | 28 / 28 | Fixed raw `0x8B4` (`128x32`) | Inline (`+0x814`) | Base `sw[0]`/`sw[28]` |
| `AGYE` | `sel` | `0x26C0B28` | `0x2726F58` | 188 / 188 | Fixed raw `0x8B4` (`128x32`) | Inline (`+0x814`) | Base `sw[56]`/`sw[244]` |
| `A2GE` | `note` | `0x002DCF8` | `0x0057A48` | 156 / 156 | Sub-archive, LZ10 `0x1000` | `0x002DCD8` | `0x31724`/`0x3171C`, `0x31720`/`0x31718` |
| `A2GE` | `nolb` | `0x0078AB8` | `0x007FDD0` | 122 / 122 | Sub-archive, LZ10 `0x0400` | `0x0078A98` | `0x31740`/`0x31738`, `0x3173C`/`0x31730` |
| `A2GE` | `cho` | `0x08C4464` | `0x090C180` | 225 / 239 | Sub-archive, LZ10 `0x10B4` | Inline (`+0x1014`) | `0x3AEC8`, `0x3AEC0` |
| `A2GE` | `ba` | `0x0955648` | `0x0963890` | 26 / 26 | Fixed raw `0x8B4` (`128x32`) | Inline (`+0x814`) | Base `sw[0]`/`sw[26]` |
| `A2GE` | `sel` | `0x0971AD8` | `0x09BE5FC` | 141 / 141 | Fixed raw `0x8B4` (`128x32`) | Inline (`+0x814`) | Base `sw[52]`/`sw[193]` |
| `YG3E` | `note` | `0x0BDA04C` | `0x0D18E28` | 212 / 212 | Sub-archive, LZ10 `0x1000` | Separate | `0xA44D4`, `0xA44F4`/`0xA4514` |
| `YG3E` | `nolb` | `0x0BD0D00` | `0x0D106F0` | 144 / 144 | Sub-archive, LZ10 `0x0400` | Separate | `0xA44CC`, `0xA44EC`/`0xA450C` |
| `YG3E` | `cho` | `0x0896978` | `0x08C1460` | 129 / 210 | Sub-archive, LZ10 `0x10B4` | Inline (`+0x1014`) | `0xACC74`, `0xACC78` |
| `YG3E` | `ba` | `0x0902C74` | `0x090EBEC` | 22 / 22 | Fixed raw `0x8B4` (`128x32`) | Inline (`+0x814`) | Base `sw[0]`/`sw[22]` |
| `YG3E` | `sel` | `0x091AB64` | `0x0960564` | 128 / 128 | Fixed raw `0x8B4` (`128x32`) | Inline (`+0x814`) | Base `sw[44]`/`sw[172]` |

In `YG3E`, `arm9.bin` holds a 3-slot language table at `0xA44C0..0xA451F` (slot 0 = JP, slots 1 & 2 = EN).

## 4. Pixel & Tile Formats

- **4bpp packing**: Low nibble = left pixel (`x % 2 == 0`), high nibble = right pixel (`x % 2 == 1`). Palettes use 15-bit little-endian BGR555 (16 colors = 32 bytes).
- **`note` (`0x1000` bytes)**: 128×64 pixels arranged as two 64×64 (`8×8` tile) halves side-by-side (left half at `+0x000`, right half at `+0x800`). Includes top border (`y=0..1`) and bottom border (`y=47..49`). Uses an 8px-tall pre-rendered UI font with a 1px drop shadow (palette index `2` = ink, `14` = shadow, `15` = card background).
- **`nolb` (`0x0400` bytes)**: 128×16 pixels with the centered Court Record name. Tile index: `x//32*8 + y//8*4 + x//8%4`. The font is 1-bit: index `1` is the background and `2` the ink.
- **`cho` (`0x10B4` bytes)**: Header `03 05 02 00` + `u32 px_off=0x14` + `u32 px_size=0x1000` + `u32 pal_off=0x1014` + `u32 pal_size=0xA0`. Pixel payload is **linear 4bpp 256×32** (stride 128 bytes/row), followed by 5×16-color BGR555 palettes.
- **`ba` / `sel` (`0x08B4` bytes)**: Header `03 04 02 00` + `u32 px_off=0x14` + `u32 px_size=0x0800` + `u32 pal_off=0x0814` + `u32 pal_size=0xA0`. Pixel payload is **linear 4bpp 128×32** (stride 64 bytes/row), followed by 5×16-color BGR555 palettes.

### Court Record text

`note` holds the short facts of an entry, such as "Type: Evidence" or "Age: 27". In the JP table the same images hold the long description. The English long descriptions are a separate table of fixed 256×64 linear 4bpp images, stride `0x2034`, pixels at `+0x14`, ink index `8`:

| Game | Offset | Count |
| --- | --- | ---: |
| `AGYE` | `0x2B62684` | 176 |
| `A2GE` | `0xD49A3C` | 156 |
| `YG3E` | `0xE421A4` | 212 |

A description has up to three lines at `y` = 0, 16, and 32, starting at `x` = 18. It uses the `font2` glyphs and the `arm9.bin` width table. The pen position is rounded down to an even pixel. The hyphen, quotation mark, and accented letters are not in that font, so `tools/gfx_data.py` draws them from copied pixels.

HD `gs*_note_u.bin` corresponds to the long descriptions. In `AGYE`, HD numbers are 6 to 8 higher than DS numbers from entry 108 on. The facts have no HD text.

## 5. DS Bitmap Font Glyph Tables

All three USA ROMs store uncompressed **16×16 4bpp `2×2`-tile glyphs** (`128` bytes per glyph; pixel `0` = transparent, pixel `3` = glyph stroke) directly in `data.bin`:

| Game | `font1` Offset | `font2` Offset | Size | Glyph Count | `arm9.bin` Width Table |
| --- | --- | --- | --- | ---: | --- |
| `AGYE` | `0x1BCB374` | `0x1BFC374` | `0x31000` | 1,568 | `0xB3D08` |
| `A2GE` | `0x00F3CA4` | `0x0120CA4` | `0x2D000` | 1,440 | `0x94D04` |
| `YG3E` | `0x0027920` | `0x0058920` | `0x31000` | 1,568 | `0xAC2C0` (sec. `0xAC3E0`) |

`font1` holds the regular thin dialogue font (10px tall uppercase); `font2` holds the wide/bold variant. Glyph index `idx = ds_code - 0x80` matches `tools/charmap.py:DS_TO_CHAR`.

## 6. DS vs. HD Record Counts

| Game | `note` (DS EN / HD) | `nolb` (DS EN / HD) | `cho` (DS EN / HD) | `sel` (DS EN / HD) | `ba` (DS EN / HD) |
| --- | :---: | :---: | :---: | :---: | :---: |
| `AGYE` / `GS1` | 177 / 178 | 143 / 144 | 351 / 349 | 188 / 188 | 28 / 28 |
| `A2GE` / `GS2` | 156 / 157 | 122 / 122 | 239 / 239 | 141 / 141 | 26 / 26 |
| `YG3E` / `GS3` | 212 / 212 | 144 / 145 | 210 / 154 | 128 / 129 | 22 / 23 |

Notes:
- `tools/label_revisions.py` lists every label that changes. `tools/gfx_data.py:patch_data_bin()` redraws them. Archives keep their original span, so no `arm9.bin` pointer changes.
- Buttons are drawn with Nimbus Sans, a Helvetica clone, which must be installed. Names and facts reuse letters cut from the original images.
- The build needs Pillow.
