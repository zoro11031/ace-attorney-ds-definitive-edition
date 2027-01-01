# Talk Menu Findings

Read-only reverse-engineering findings for the three USA Nintendo DS Ace Attorney ROMs (`AGYE`, `A2GE`, `YG3E`). All RAM addresses are 32-bit ARM (`file_off = ram_addr - 0x02000000`).

---

## 1. Native checkmarks

All three games already draw a red check on a Talk topic that has been read. This was seen on screen in each game. An earlier version of this document said that the checks did not exist, based on a search for sprite names. That was wrong, so the ROM patches add no Talk checkmarks. Section 2 is reference data for the Talk menu; the patches do not use it.

---

## 2. Verified Talk Menu Addresses & Literal Pools

| Field | `AGYE` | `A2GE` | `YG3E` |
| --- | --- | --- | --- |
| Talk state machine entry | `0x0205548C` (`+0x05548C`) | `0x0205374C` (`+0x05374C`) | `0x02050494` (`+0x050494`) |
| Talk button load loop | `0x0205558C` (`+0x05558C`) | `0x02053850` (`+0x053850`) | `0x02050564` (`+0x050564`) |
| `RegisterObjSprite` call | `0x020555C4` / `0x020555E8` -> `0x02042FE8` | `0x02053884` / `0x020538A8` -> `0x0203EFE0` | `0x020505B0` / `0x0205176C` -> `0x0203C560` |
| `sw_sel1..4` ptr array | `0x020BC4CC` | `0x0209A118` | `0x020B2710` (`-> 0x020B2B44..5C`) |
| OBJ table entry (`sw_sel1`) | `0x020BA190` (idx 109) | `0x02097BFC` (idx 110) | `0x020AE818` (idx 111) |
| `sw_sel` entry stride | `0x8B4` | `0x8B4` | `0x8B4` |
| `talk_table` base (BSS) | `0x020CE608` | `0x020AA60C` | `0x020BCAAC` |
| `g_main` | `0x020CEB08` | `0x020AB58C` | `0x020BD2EC` |
| Topic ID register in loop | `[r6]` (`r10 = 0..3`) | `[r6]` (`r10 = 0..3`) | `[r10]` (`r6 = 0..3`) |
| `sw_sel` EN `data.bin` base | `0x02726F58` | `0x009BE5FC` | `0x00960564` (via lang tbl `0x020B24B0`) |
| `sw_sel` JP `data.bin` base | `0x026C0B28` | `0x00971AD8` | via lang tbl `0x020B24B0` |

### `YG3E` Load Loop (`0x02050564..0x020505B0`)

```arm
02050564: ldrb r11, [r10]            ; topic_id = entry->topics[i]
02050568: cmp  r11, #0xFF
...
0205057c: ldr  r0, =0x020B2710       ; sw_sel1..4 name ptr array
02050580: ldrb r2, [r7, #0x4]        ; base OAM slot
02050584: ldr  r1, [r0, r6, lsl #2]  ; sw_sel_names[i]
02050588: ldr  r0, =0x020BD2EC       ; g_main
0205058c: ldr  r3, =0x000008B4       ; entry size (linear 4bpp 128x32 + 5 pals)
02050590: ldrb r12, [r0, #0x4]       ; language index
02050594: add  r0, r2, r6            ; slot = base_slot + i
...
020505a8: mov  r2, r3
020505ac: mla  r2, r11, r2, r12      ; data_bin_off = sw_sel_base + topic_id * 0x8B4
020505b0: bl   0x0203C560            ; RegisterObjSprite(slot, name, data_bin_off, 0x8B4)
```

### `AGYE` / `A2GE` Load Loop (`0x0205558C` / `0x02053850`)

Both games use the same logic, branching directly on `[g_main + 0x4] == 1` (English vs Japanese) to select `sw_sel_en_base` or `sw_sel_jp_base`:
- `AGYE`: `0x020555A8` loads `0x02726F58` (EN) or `0x026C0B28` (JP), calls `0x02042FE8`.
- `A2GE`: `0x02053868` loads `0x009BE5FC` (EN) or `0x00971AD8` (JP), calls `0x0203EFE0`.

---

## 3. HD text files

All 15 US English UI text tables are present and decrypt cleanly with `tools/crypto.py:decrypt_bytes` into fullwidth UTF-16LE strings (`\x00` + index-byte separated) under `Phoenix Wright Ace Attorney Trilogy/PWAAT_Data/StreamingAssets/GS{1,2,3}/scenario/`:

| Game | `ba` | `sel` | `cho` | `note` | `nolb` |
| --- | --- | --- | --- | --- | --- |
| `GS1` (`AGYE`) | `gs1_ba_u.bin` (1,024 B) | `gs1_sel_u.bin` (5,888 B) | `gs1_u.cho` (12,992 B) | `gs1_note_u.bin` (24,864 B) | `gs1_nolb_u.bin` (5,040 B) |
| `GS2` (`A2GE`) | `gs2_ba_u.bin` (848 B) | `gs2_sel_u.bin` (4,256 B) | `gs2_u.cho` (10,224 B) | `gs2_note_u.bin` (21,200 B) | `gs2_nolb_u.bin` (4,224 B) |
| `GS3` (`YG3E`) | `gs3_ba_u.bin` (784 B) | `gs3_sel_u.bin` (3,936 B) | `gs3_u.cho` (6,624 B) | `gs3_note_u.bin` (28,400 B) | `gs3_nolb_u.bin` (5,008 B) |

Sample decrypted entries:
- `gs1_ba_u.bin`: `Fey & Co. Law Offices`, `Office`, `Detention Center`, `Grossberg Law Offices`, `Bluecorp`
- `gs1_sel_u.bin`: `Your name`, `What happened`, `You and the Chief`, `Mia`, `Maya`
- `gs1_u.cho`: `Phoenix Wright`, `Larry Butz`, `Mia Fey`, `Cinder Block`, `Cindy Stone`
- `gs2_ba_u.bin`: `Wright & Co. Law Offices`, `Detention Center`, `Hotti Clinic`, `Kurain Village`, `Meditation Room`
- `gs2_sel_u.bin`: `Channeling`, `What happened`, `"Dream"`, `Not guilty`, `Evidence?`
- `gs3_ba_u.bin`: `Wright & Co. Law Offices`, `Detention Center`, `Atmey Detective Agency`, `Basement Warehouse`, `Main Exhibition Hall`
- `gs3_sel_u.bin`: `Sacred Urn`, `What to do`, `Last year's incident`, `Pearl`, `Maya`

The labels are replaced by `tools/gfx_data.py` from the list in `tools/label_revisions.py`. See `docs/gfx_data_spec.md`.
