# Auxiliary Text Storage Findings (AA1, JFA, T&T)

This report documents where each HD Trilogy English auxiliary file (`*_u.bin`, `*_u.cho`, and non-scenario `*_u.mdt`) corresponds to data in the three USA Nintendo DS ROMs (`AGYE`, `A2GE`, `YG3E`).

## Summary Table

| HD File | Purpose | HD Format & Size (GS1 / GS2 / GS3) | DS Storage | DS Evidence / Location |
| --- | --- | --- | --- | --- |
| `gs*_note_u.bin` | Court Record descriptions | UTF-16LE full-width records (`<u16 idx>` + text + `<u16 0x0000>`), 178 / 157 / 212 records | Pre-rendered tile graphics in `data.bin` | No table text hits in `arm9.bin` or `data.bin`. `arm9.bin` references OBJ sprite labels `itemnote` and `mannote`. In the US ROMs those hold only short facts. The descriptions are a separate table (`docs/gfx_data_spec.md`, section 4). |
| `gs*_nolb_u.bin` | Court Record names and ages | UTF-16LE full-width records, 144 / 122 / 145 records | Pre-rendered tile graphics in `data.bin` | Zero text hits. `arm9.bin` references OBJ sprite labels `itemnolb` and `mannolb` (plus `itemntdt`/`manntdt`). |
| `gs*_sel_u.bin` | Talk topics | UTF-16LE full-width records, 188 / 141 / 129 records | Pre-rendered tile graphics in `data.bin` | Zero text hits as a table. `arm9.bin` references OBJ sprite labels `sw_sel1` through `sw_sel4`. |
| `gs*_u.cho` | Choices | UTF-16LE full-width records, 349 / 239 / 154 records | Pre-rendered tile graphics in `data.bin` | Zero text hits as a table. `arm9.bin` references OBJ sprite labels `select1`, `select2`, `select3`. |
| `gs*_ba_u.bin` | Move locations (`basho`) | UTF-16LE full-width records, 28 / 26 / 23 records | Pre-rendered tile graphics in `data.bin` | Zero text hits as a table. `arm9.bin` references OBJ sprite labels `sw_bas1` through `sw_bas4`. |
| Speaker names | Dialogue box speaker labels | Selected by `.mdt` control code | Pre-rendered tile graphics in `data.bin` | Zero text hits for speaker name tables in `arm9.bin` or `data.bin`. |
| `sys_mes_u.mdt` | System and save/load messages | `.mdt`, `n_msg` = 52 / 38 / 54 | LZ10-compressed `.mdt` in `mes_all.bin` | English entries: AA1 sc=36 (eid=73), JFA sc=22 (eid=45), T&T sc=42 (eid=85). |
| `ev0_mes_u.mdt` | Rise from the Ashes extra event script (GS1 only) | `.mdt`, `n_msg` = 75 | LZ10-compressed `.mdt` in `mes_all.bin` | English entry: AA1 sc=35 (eid=71). Absent in GS2 and GS3. |
| `actionEditor_u.mdt` | Villain breakdown/outburst script snippets | `.mdt`, `n_msg` = 10 / 3 / 7 | No matching `mes_all.bin` entry | Listed as unused in `tools/mapping_usa.json` for all three games. |

## DS ROM Layout Notes

- All three ROMs store `data.bin` as FAT file 0, `mes_all.bin` as FAT file 1, and `sound_data.sdat` as FAT file 2. The remaining files under `english/` and `japanese/` (`dtb.bin`, `hmm.bin`, `mdc.bin`, `phn.bin`, `str.bin`, `tree.bin`) hold microphone voice-recognition data.
- `mes_all.bin` header: `<u32 entry_count>`, followed by `entry_count` pairs of `<u32 offset, u32 size>`. English entries are Nintendo DS BIOS LZ10-compressed (`0x10` header). In GS1, the 37 even-numbered (Japanese) entries do not have this header.
- `data.bin` compression differs between GS1 and GS2/GS3:
  - GS1 (`AGYE`, 49,727,656 bytes) begins with `<u32 count=450>` followed by `<u32 offset, u32 size>` pairs. Sample entries `[0, 10, 100, 200, 300, 400, 449]` begin with `0x30` (BIOS RLE header, 0/450 entries start with `0x10`).
  - GS2 (`A2GE`, 15,705,200 bytes) and GS3 (`YG3E`, 17,285,628 bytes) begin directly with LZ10 data (`10 00 c2 00 ...`, uncompressed size `0x00c200`).
- HD Trilogy `.mdt` English text uses `codepoint + 0x80` with full-width Unicode Latin characters (`U+FF01..U+FF5E`) and full-width space (`U+3000`).

## Exact `arm9.bin` Asset Label Offsets

| Label | GS1 (`AGYE`) | GS2 (`A2GE`) | GS3 (`YG3E`) |
| --- | --- | --- | --- |
| `itemnote` | `0xb7a24`, `0xca08c`, `0xca0e0` | `0x972f8`, `0xa556c`, `0xa55d8` | `0xb0578`, `0xb72ac`, `0xb72cc`, `0xb7394` |
| `itemnolb` | `0xb7a30`, `0xca068`, `0xca074` | `0x97304`, `0xa5554`, `0xa5560` | `0xb0584`, `0xb7298`, `0xb72b8`, `0xb73a8` |
| `itemntdt` | `0xb7a3c`, `0xca05c`, `0xca080` | `0x97310`, `0xa5578`, `0xa5584` | `0xb0590`, `0xb72d8`, `0xb73bc` |
| `mannote` | `0xb7374`, `0xc9f64`, `0xc9f7c` | `0x97078`, `0xa5454`, `0xa549c` | `0xb05a4`, `0xb7270`, `0xb7288`, `0xb73a0` |
| `mannolb` | `0xb7304`, `0xc9f9c`, `0xc9fb4` | `0x97080`, `0xa547c`, `0xa54a4` | `0xb05ac`, `0xb7260`, `0xb7278`, `0xb73b4` |
| `manntdt` | `0xb736c`, `0xc9fe4`, `0xc9ff4` | `0x97088`, `0xa54ec`, `0xa5534` | `0xb05b4`, `0xb7290`, `0xb73c8` |
| `select1..3` | `0xb47c0`, `0xb47c8`, `0xb47d0`, `0xb78cc`, `0xb78d4`, `0xb78dc` | `0x9566c`, `0x95674`, `0x9567c`, `0x97198`, `0x971a8`, `0x971b0` | `0xaddd8`, `0xadde0`, `0xadde8`, `0xb06a8`, `0xb06b0`, `0xb06b8` |
| `sw_bas1..4` | `0xb743c`, `0xb7454`, `0xb745c`, `0xb78ac`, `0xbc46c`, `0xbc47c`, `0xbc49c`, `0xbc4a4` | `0x971b8`, `0x971c0`, `0x971c8`, `0x971d0`, `0x9a0c8`, `0x9a0d0`, `0x9a0f0`, `0x9a100` | `0xb06d0`, `0xb06d8`, `0xb06e0`, `0xb06e8`, `0xb2aec`, `0xb2af4`, `0xb2afc`, `0xb2b04` |
| `sw_sel1..4` | `0xb786c`, `0xb7874`, `0xb787c`, `0xb7884`, `0xbc474`, `0xbc484`, `0xbc48c`, `0xbc494` | `0x971d8`, `0x971e0`, `0x971e8`, `0x971f0`, `0x9a0d8`, `0x9a0e0`, `0x9a0e8`, `0x9a0f8` | `0xb0700`, `0xb0708`, `0xb0710`, `0xb0718`, `0xb2b44`, `0xb2b4c`, `0xb2b54`, `0xb2b5c` |

## HD Auxiliary File Record Counts

| Game | `note_u.bin` | `nolb_u.bin` | `sel_u.bin` | `u.cho` | `ba_u.bin` |
| --- | --- | --- | --- | --- | --- |
| GS1 | 178 (idx `0..177`) | 144 (idx `0..143`) | 188 (idx `0..187`) | 349 (idx `0..348`) | 28 (idx `0..27`) |
| GS2 | 157 (idx `0..176`, sparse) | 122 (idx `0..121`) | 141 (idx `0..140`) | 239 (idx `0..238`) | 26 (idx `0..25`) |
| GS3 | 212 (idx `0..224`, sparse) | 145 (idx `0..144`) | 129 (idx `0..128`) | 154 (idx `0..153`) | 23 (idx `0..22`) |

In `gs*_note_u.bin` and `gs*_nolb_u.bin`, ASCII commas (`,`) delimit lines within a record.

## DS vs HD Diff Counts (Comparable `.mdt` Files)

Counts below compare raw alphanumeric characters per aligned message without skipping control-code argument words, so they serve as upper bounds where control codes changed.

| Game | File | Aligned Messages | Changed (alnum raw) | Notes |
| --- | --- | --- | --- | --- |
| GS1 | `sys_mes_u.mdt` | 51 | 4 | DS lacks HD msg 8 (`Saving... Do not turn the system off.`). DS `0..7` aligns to HD `0..7`, and DS `8..50` aligns to HD `9..51`. |
| GS1 | `ev0_mes_u.mdt` | 75 | 9 | Extra episode script; exact `n_msg` match. |
| GS2 | `sys_mes_u.mdt` | 38 | 1 | Msg 8 wording (`Do not turn off the power.` -> `Saving... Do not turn the system off.`). |
| GS3 | `sys_mes_u.mdt` | 54 | 6 | Msg 8 wording, and text edits in msgs 37, 40, 43, 44, and 48 (for example, `Objection overruled.` -> `Objection denied.`). |
| GS1 | All 37 scenarios | 4,125 | 509 | Per-scenario values in `tools/mapping_usa.json`. |
| GS2 | All 23 scenarios | 3,176 | 466 | Per-scenario values in `tools/mapping_usa.json`. |
| GS3 | All 43 scenarios | 4,057 | 311 | Per-scenario values in `tools/mapping_usa.json`. |

## Scenario `n_msg` Mismatch Resolutions

1. **GS1 `sys_mes_u.mdt` (sc=36, eid=73)**: DS has `n_msg=51`, HD has `n_msg=52`. DS lacks HD message 8. DS `[0..7]` aligns 1:1 to HD `[0..7]`, and DS `[8..50]` aligns 1:1 to HD `[9..51]`.
2. **GS3 10 `*_b`/`*_c` scenarios** (`sc0_1b`, `sc1_1b`, `sc1_3_1b`, `sc2_1b`, `sc2_3_1b`, `sc3_0_0b`, `sc3_0_1b`, `sc4_3_0b`, `sc4_3_2b`, `sc4_3_2c`): Every DS continuation file retains the exact `n_msg` of its parent scenario (`sc0_1`, `sc1_1`, `sc1_3_1`, `sc2_1`, `sc2_3_1`, `sc3_0_0`, `sc3_0_1`, `sc4_3_0`, `sc4_3_2`). Every offset in `ds_offs[hd_n_msg .. ds_n_msg - 1]` matches the parent scenario offset table verbatim. Valid messages are `0 .. hd_n_msg - 1`, and the last valid message `hd_n_msg - 1` ends at EOF (`len(ds_data)`), not `ds_offs[hd_n_msg]`.

## Implications for Patching

- Scenario dialogue (`mes_all.bin`) and `sys_mes_u.mdt` (plus GS1 `ev0_mes_u.mdt`) can be patched directly as `.mdt` text using `tools/mapping_usa.json`.
- `gs*_note_u.bin`, `gs*_nolb_u.bin`, `gs*_sel_u.bin`, `gs*_u.cho`, `gs*_ba_u.bin`, and speaker names are images in `data.bin`. `tools/gfx_data.py` redraws the images listed in `tools/label_revisions.py`. Speaker names are unchanged.
