# ARM9 Quality-of-Life Reverse-Engineering Specification (US DS ROMs)

Target ROMs (all uncompressed `arm9.bin`, `OV9 = 0`, loaded at `0x02000000`):

| Game | Code | `arm9.bin` Size | Static End | `g_main` | `g_key` | Font Width Table |
| --- | --- | --- | --- | --- | --- | --- |
| Ace Attorney (USA) | `AGYE` | `0xCCEF8` | `0x020CCEF8` | `0x020CEB08` | `0x020CDEDC` | `0x020B3D08` |
| Justice for All (USA) | `A2GE` | `0xA6A38` | `0x020A6A38` | `0x020AB58C` | `0x020A9CC0` | `0x02094D04` |
| Trials and Tribulations (USA) | `YG3E` | `0xB9258` | `0x020B9258` | `0x020BD2EC` | `0x020BC4D0` | `0x020AC2C0` |

All verified hook points in this document are **32-bit ARM** instructions (not Thumb). File offset equals `RAM_addr - 0x02000000`. All byte signatures are verified by running `python3 tools/arm9_locate.py` (44/44 passing checks).

---

## 1. B-Button Fast-Forward on Unread Text

All three US ROMs gate B-button fast-forward on `msg->flags & 0x800` (`MSG_FLAG_ALREADY_READ`, bit 11).

Confirmed in `AGYE 0x02025040`:
```arm
02025040: bl    0x02023720         ; IsMessageRead(g_main, msg_id + base_msg_id)
02025044: cmp   r0, #0
02025048: ldrne r0, [r4]
0202504c: orrne r0, r0, #0x800     ; set ALREADY_READ
02025050: strne r0, [r4]
02025054: ldreq r0, [r4]
02025058: biceq r0, r0, #0x800     ; clear ALREADY_READ
0202505c: streq r0, [r4]
```
(`A2GE` equivalent `IsMessageRead`: `0x02024280`; `YG3E` equivalent `IsMessageRead`: `0x02025180`. All 4 callers in each game exclusively update `msg->flags & 0x800`.)

### Gate Locations in `MessageWork_Update`

| Game | Gate 1 (`beq` after `0x800` test before B-button check) | Gate 2 (`beq` after `0x800` test before forcing delay=0) | Original Instruction Bytes |
| --- | --- | --- | --- |
| `AGYE` | `0x02024B28` (`+0x024B28`) | `0x02024B6C` (`+0x024B6C`) | `0a00000a` (`beq`), `0200000a` (`beq`) |
| `A2GE` | `0x02025518` (`+0x025518`) | `0x0202555C` (`+0x02555C`) | `0a00000a` (`beq`), `0200000a` (`beq`) |
| `YG3E` | `0x02023618` (`+0x023618`) | `0x02023654` (`+0x023654`) | `0800000a` (`beq`), `0200000a` (`beq`) |

**Register Contract at Gate 1 / Gate 2:**
- `r10`: `MessageWork*` (`[r10 + 0x00]` = `flags`, `[r10 + 0x51]` = `text_speed`, `[r10 + 0x53]` = `text_timer`).
- `[g_key + 0x00] & 0x0002`: B button held (`KEY_B`).
- `[g_key + 0x02] & 0x0001`: A button/touch trigger bit.
- `r8`: `0` in `AGYE`/`A2GE` (`movne r9, r8`); literal `#0` in `YG3E`.

**Patch:** The gates stay. The four `bl IsMessageRead` calls that update `0x800` go to `qol_message_read()`. When Hold B to Skip is All, it returns 1 for message ids 128 to `0xFFFE`. The record of read messages in `g_main` does not change. The page wait and the pauses in a sentence test the same flag, so they are skipped too.

The scene check 5 instructions before Gate 1 (`(msg->unk_72 >> 4) == 1`) blocks B in some scenes. `qol_no_skip_stub` replaces its shift and returns 0 when the setting is All.

---

## 2. Unlock All Episodes from Title Screen

Each game has a 5-instruction ARM helper `GetUnlockedEpisodeCount()` that reads the high nibble of a single byte in `g_main`:

| Game | Function Address (RAM / File Off) | `g_main` Field | Callers (6 each) | Patch Bytes | Return Value |
| --- | --- | --- | --- | --- | --- |
| `AGYE` | `0x02025CCC` (`+0x025CCC`) | `[0x020CEB08 + 0x6A] >> 4` | `0x0204AFCC`, `0x0204BC20`, `0x0204BE38`, `0x0204BFDC`, `0x0204C160`, `0x0204C390` | `05 00 a0 e3 1e ff 2f e1` | `5` (cases 1-1 through 1-5) |
| `A2GE` | `0x02026728` (`+0x026728`) | `[0x020AB58C + 0x86] >> 4` | `0x020474B0`, `0x020480A4`, `0x020482B4`, `0x02048444`, `0x020485B0`, `0x020487D8` | `04 00 a0 e3 1e ff 2f e1` | `4` (cases 2-1 through 2-4) |
| `YG3E` | `0x02028DDC` (`+0x028DDC`) | `[0x020BD2EC + 0x86] >> 4` | `0x0203FB78`, `0x0203FD64`, `0x0203FEF0`, `0x020400E8`, `0x020402FC`, `0x02040E34` | `05 00 a0 e3 1e ff 2f e1` | `5` (cases 3-1 through 3-5) |

Off-by-one verified at all three right-arrow guards (`AGYE 0x0204BFD0`, `A2GE 0x0204843C`, `YG3E 0x0203FEE8`):
```c
if (cur_ep == MAX_EP_INDEX) return;           // AGYE/YG3E: 4, A2GE: 3
if (GetUnlockedEpisodeCount() <= cur_ep + 1) return;
```
The patch redirects the helper to `qol_unlocked_episodes()`. It returns `5` (`AGYE`/`YG3E`) or `4` (`A2GE`) when Unlock All Episodes is Yes. Otherwise it returns the original value. The game's own save data does not change.

---

## 3. Text Speed Frame-Delay Routine & Title Screen Options Hook

### 3a. Text Speed Pipeline 

All three games share identical text-speed logic:
1. **Default init** at message start sets `msg->text_speed` (`+0x51`) and `msg->delay` (`+0x52`).
2. **`.mdt` opcode `0x0B`** sets `msg->text_speed = *(u16*)msg->cur`, mapping `0xFF -> 3`.
3. **Frame delay lookup** in `MessageWork_Update` translates `r9 = msg->text_speed` through a 16-entry `u32` English table:
   `[0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8]`

| Game | Default Init | `.mdt` Opcode `0x0B` | Frame Delay Hook Point | English Speed Table | Opcode Jump Table |
| --- | --- | --- | --- | --- | --- |
| `AGYE` | `0x02024F08` | `0x0202AC48` | `0x02024BAC` | `0x020B3C48` | `0x020B3F98` |
| `A2GE` | `0x020258CC` | `0x0202B950` | `0x0202559C` | `0x02094C44` | `0x02094F94` |
| `YG3E` | `0x02023498` | `0x0202ADE0` | `0x02023694` | `0x020AC050` | `0x020ABE50` |

**Patch:** The speed lookup becomes a `bl` to `qol_text_speed_stub`, which calls `qol_text_speed(speed, msg)`:
- Normal: the original table.
- 1.5x, 2x, 3x, 4x: the original delay divided by this number. The game counts whole frames, so the fraction is spread over consecutive characters by script address.
- Instant: 0. The game draws the next character in the same frame.

Two kinds of text always use the original speed:
- Boxes that advance without a button press (opcode `0x2E` or `0x0D`), so that they stay in time with the scene.
- Typewriter text (`msg[0x33] == 2`), used by the date and location cards.

C code expects `sp` to be a multiple of 8. In `AGYE`, `sp` is 4 bytes off this alignment in the main loop, so the stubs in `asm/qol_hooks.S` align it before they call C code.

**Autoplay:** Opcodes `0x02`, `0x0A`, and `0x2D` share the handler that waits for a button at the end of a box. Their entries in the opcode table point to `qol_page_wait()`. After 90 frames it sets flag `0x4000`, which the game uses for a touch on the arrow button. The 90 frames start again when the same box is shown again and when the Court Record closes. Choices (`0x08`, `0x09`) and cross-examination statements use other opcodes and still wait for the player.

### 3b. Title Menu and Options Screen

The Main engine drives the bottom touch screen in all three games (`POWCNT1 = 0x020F`, bit 15 clear). BG0 is the 3D layer. The menus draw their buttons on it as textured quads.

The title menu has its own state table: init, fade-in, input, then the exit states. The input state (`table[2]`) runs every frame while the menu is shown.

| Field | `AGYE` | `A2GE` | `YG3E` |
| --- | --- | --- | --- |
| Input state slot (`table[2]`) | `0x020BBC04` | `0x02099870` | `0x020B1CA8` |
| Input state handler | `0x0204D16C` | `0x02049564` | `0x0203EC38` |
| Active menu index in `work` | `+0xE31` | `+0xE41` | `+0xE41` |
| `HasSave()` | `0x020287E0` | `0x02029324` | `0x02025D54` |
| `DrawQuad(x, y, w, h, depth, image, u, v, sw, sh, fade, scale, selected)` | `0x02040ED0` | `0x0203D108` | `0x0203B6C8` |
| `CursorFrame(x, y, w, h, animate)` | `0x02037124` | `0x020374A0` | `0x02039E70` |
| Main shadow OAM | `0x020CFC54` | `0x020ABD5C` | `0x020BDAC4` |
| Main `DISPCNT` shadow | `0x020CE2E0` | `0x020AA0E4` | `0x020BC884` |
| VBlank hook (`bl DC_FlushRange` before `GX_LoadOam`) | `0x02019E10` | `0x02019A74` | `0x02018EA8` |

- The menu is `work + work[index] * 188`. Buttons start at `+28`, 26 bytes each: `+4` selected, `+5` hidden, `+8` x, `+10` y. Button 0 is New Game, button 1 is Continue, and button 2 is an unused language button.
- The table at `AGYE 0x020BBBC4`, `A2GE 0x02099834`, and `YG3E 0x020B1CF0` belongs to a different menu. It does not run while New Game is displayed.
- `DrawQuad` accepts `-1` for the size and source fields to use the full image. Images 75, 76, and 77 are the New Game text, left cap, and right cap.

`asm/qol_options.c` replaces `table[2]`. It adds the Options button as the third entry and draws the Options screen with the game's button plate, arrows (`epi_sel0`, `epi_sel1`), and Back tab. `tools/arm9_patch.py` copies the arrow and tab pixels from the source ROM. `tools/render_labels.py` generates the text labels as compressed data, and `label_cell()` unpacks them. The format is similar to LZ10 with longer matches. It is 20% smaller for the labels. This takes longer than one VBlank, so `request_draw()` draws the tiles into an image of OBJ VRAM in main RAM. `show_objs()` copies the image in the next VBlank. The image is in the VRAM buffer of the backlog, which is not in use on the title screen. The scenes use OBJ tiles that are loaded before the title menu, for example the gray bars. `request_draw()` therefore copies OBJ VRAM and palettes 12 to 15 to the backlog's box list first, and `qol_vblank()` restores them when the labels are hidden.

| Option | Values | Default |
| --- | --- | --- |
| Quality of Life | On, Off | On |
| Text Speed | Normal, 1.5x, 2x, 3x, 4x, Instant | Normal |
| Autoplay | On, Off | Off |
| Hold B to Skip | All, Read | Read |
| Unlock All Episodes | Yes, No | No |

Quality of Life controls the backlog, the Examine icons, and saving without quitting. The other options do not depend on it. Turning Autoplay on sets Text Speed to Normal; the speed can be changed afterward. A description of the selected option is shown above the Back tab. Yes for Unlock All Episodes requires confirmation. New features that change how the game plays must check `qol_extras_on()`.

When the Options button is pressed, it repeats the New Game animation: 21 frames of blinking, 11 frames of holding, and 3 frames of turning by 24 degrees each. The `fade` argument of `DrawQuad` is this angle, where `0x10000` is a full turn.

The Capcom logo is skipped. The boot state that loads it (`AGYE 0x0201A784`, `A2GE 0x0201A384`, `YG3E 0x0201989C`) branches to the end of the state that hides it.

The settings are an 8-byte record at offset `0x70` of the save chip: `"QOL"`, version `1`, text speed, extras off, flags (bit 0 unlock all, bit 1 skip read text only, bit 2 Autoplay), checksum. The games use `0x00..0x47` for a header and `0x80` onward for save slots. The record is read when the title menu first accepts input and written when the player leaves the Options screen.

| Function | `AGYE` | `A2GE` | `YG3E` |
| --- | --- | --- | --- |
| Card lock | `0x020688AC` | `0x02060AA0` | `0x020756DC` |
| Card unlock | `0x02068850` | `0x02060A48` | `0x0207572C` |
| Card read `(ram, len, offset)` | `0x02068788` | `0x02060978` | `0x0207577C` |
| Card write `(ram, len, offset)` | `0x020686C0` | `0x020608A4` | `0x0207584C` |

Call read and write once per frame until the result is `1` (done) or `-1` (error). The lock function returns 0 when the card is in use. A transfer stops with an error after 120 frames without a lock.

- After a read error, the settings keep their default values.
- After a write error, the Options screen closes and the change stays in memory. It is written the next time the player leaves the Options screen.

### 3c. Script Compression and Patch Size

`lz10.recompress()` compresses an edited script and reuses the original compressed bytes where the text did not change, including text that moved. LZ10 references are relative, so an insertion changes the references across it for the next 4096 bytes. These bytes are new data in the patch.

The decompressed script goes into a fixed RAM buffer. The build stops if a script is larger.

| | `AGYE` | `A2GE` | `YG3E` |
| --- | --- | --- | --- |
| Buffer | `0x0211E1C0` | `0x020EE298` | `0x02104160` |
| Size | `0x2D000` | `0x3E800` | `0x32000` |

---

## 4. Talk topic checkmarks

All three games draw a red check on topics that have been read. No patch is needed. Addresses of the Talk menu are in `docs/talk_checkmarks_spec.md`.

---

## 5. Hotspot indicators and dialogue backlog

Both features are part of the Quality of Life option. Their per-game addresses are in `tools/qol_hotspot.py` and `tools/qol_backlog.py`.

### 5a. Dialogue backlog

`asm/qol_backlog.c` records each character when the game draws it and keeps the last 32 text boxes. SELECT opens the backlog. None of the three games use SELECT. X is not free: it presents evidence.

`qol_vblank` runs in the main loop, so `run_backlog()` has its own loop there until the backlog is closed. The first page is drawn in main RAM while the scene is still visible. `swap_screen()` then exchanges it with the used part of VRAM and the palette in one VBlank (about 23 of 71 lines in melonDS). The same exchange restores the scene when the backlog is closed. `BG0HOFS` and `BG0VOFS` are write-only, so their values come from the copies that the game keeps at `0x48` and `0x46` bytes before its `DISPCNT` copy. When the list scrolls, the new row and map are drawn in main RAM and copied to VRAM at the start of the next VBlank. SELECT is ignored during a screen fade, during a touch, and on the title screen. The record is cleared at the title screen.

Input that is used in the backlog must not reach the scene:

- `READ_TOUCH` calls a function for each enabled touch area of the scene, for example the Court Record button. The table has 32 entries of 16 bytes at `g_touch + 0x10`, and bit 0 of the first byte enables an entry. `run_backlog()` clears these bits and restores them when the backlog is closed.
- The game's logic runs after `qol_vblank` with the keys that were read last. After the scene is restored, `wait_for_release()` waits until the held keys and the touch are released, and clears the pressed and repeated keys.

Controls: Up and Down scroll, Left, Right, L, and R move one page, and dragging the text or the scroll bar scrolls. B, SELECT, or the Back button closes the screen.

### 5b. Hotspot indicators

`asm/qol_hotspot.c` wraps the Examine handler. It shows a magnifying glass when the cursor is over a spot that can be examined, and a red check when its message has been read. It uses OAM slot 0, tiles 508 to 511, and palette 15.

The game marks a message as read when the next message starts. The handler therefore also shows the check when the message is the last one shown (`MessageWork + 0x4A`).

### 5c. Save without quitting

START opens the save prompt. In the original games, Yes saves and goes to the title screen, and No returns to the scene. When Quality of Life is on, the prompt asks "Return to title screen?" after the save, with No selected.

The prompt is mode 10 (`g_main + 8`). Entering it copies the scene to backup buffers and the previous mode to `g_main + 0xC`. The state is at `g_main + 9`, and the answer is at `g_main + 0x23` (0 Yes, 1 No).

| State | Function |
| --- | --- |
| 3 | Shows the prompt and saves |
| 7 | Waits 60 frames |
| 4 | Leaves a prompt opened with START: title screen for Yes, scene for No |
| 5 | Leaves a prompt at the end of a chapter (`g_main + 0xB` is not 0) |
| 6 | Shows an error, then returns to state 3 |

Entries 3, 4, and 7 of the state table are replaced. The addresses are in `tools/qol_save.py`.

- `qol_save_done()` replaces state 7. After 60 frames it calls state 6, which shows the prompt again, and then points the message at a script in the ITCM code. The question is not in `mes_all.bin`, because a change there gives a new script ID.
- `qol_save_ask()` replaces state 3. Yes to the second question goes to the original state 7 and does not save. In `A2GE` and `YG3E`, the menu starts the message "Do not turn off the power." for Yes, so the function erases and ends it.
- `qol_save_exit()` replaces state 4. It clears the flag of the second question and calls the original function.

Saves at the end of a chapter use state 5 and do not change.

The prompt text is in the system script in `mes_all.bin` (entry 73 in `AGYE`, 45 in `A2GE`, 85 in `YG3E`): message 1 was "Save game and suspend play?", and message 6, shown after the save, was "Suspending game." `SYSTEM_MESSAGES` in `tools/build_usa_roms.py` changes them to "Save your game?" and "Game saved.", which are correct for both settings.

Message 4 is shown when the game starts with B and R held. It was "Erase all data and restore default settings?" and is now "Erase all save data?", because the settings record at `0x70` is not erased.

### 5d. Saves from a different version

A save in the middle of a chapter contains positions in the scripts. It is valid only with the scripts that it was made with. Continue compares the scripts first and shows a warning when they are different. In the warning, "Continue" starts the chapter from its beginning, and "Cancel" returns to the title menu. This does not depend on the Quality of Life option. Saves at the end of a chapter have no warning, because the load screen only uses the chapter number from them.

- **Script ID:** `script_id()` in `tools/arm9_patch.py` is the start of the SHA-256 hash of `mes_all.bin`, and never 0. `set_script_id()` writes it after the mark `QSID` in the ITCM code. `repack_rom_extended_arm9()` stops if the ID does not match the scripts.
- **Tag:** The games write a slot of 0x5588 (`AGYE`), 0x56C8 (`A2GE`), or 0x59F0 (`YG3E`) bytes. The word at the tag offset is part of it, but the games do not fill or read it, except for the checksum. `qol_save_checksum()` writes a tag there, a mix of the script ID and the checksum of the slot without the tag, and adds it to the checksum. The tag and the save are one write, so they cannot be from different saves. An original ROM or an older build can write an old tag again, but the checksum is then different, so the tag does not match.
- **Check:** `qol_title_input()` reads the first word of the slot and the tag when Continue is pressed. The warning is also shown after a read error.
- **Start of the chapter:** The save header has a flag for a save in the middle of a chapter. `qol_saved_mid_chapter()` replaces the function that reads it, and returns 0 after "Continue" in the warning. The load screen then has one button, "From chapter start.", as for a save at the end of a chapter. The header in RAM and the save on the card do not change.

| | `AGYE` | `A2GE` | `YG3E` |
| --- | --- | --- | --- |
| Slot buffer in RAM | `0x022735FC` | `0x02254ED4` | `0x0225E5A8` |
| Tag offset | `+0x3F2C` | `+0x405C` | `+0x4384` |
| Slot offsets on the card | `0x020AAAB0` | `0x0208C2F4` | `0x020A1E28` |
| Current slot function | `0x020287D0` | `0x02029314` | `0x02025D7C` |
| Middle-of-chapter flags | `0x022735FA` | `0x02254ED2` | `0x0225E5A0` |
| Function that reads the flag | `0x02028798` | `0x020292DC` | `0x02025DC0` |
| Checksum function | `0x0202829C` | `0x02028CE0` | `0x0202634C` |
| Checksum call when saving | `0x020285BC` | `0x02029024` | `0x02026098` |

---

## 6. Code-Cave & Free RAM Map

### NitroSDK Module Parameters & Memory Layout

| Field | `AGYE` | `A2GE` | `YG3E` |
| --- | --- | --- | --- |
| `modparams` addr | `0x02000B04` | `0x02000B5C` | `0x02000B5C` |
| `autoload_list` | `0x020CCEE0..0x020CCEF8` | `0x020A6A20..0x020A6A38` | `0x020B9240..0x020B9258` |
| `static_bss_start` (= `autoload_start`) | `0x020CADA0` | `0x020A66E0` | `0x020B8F00` |
| `static_bss_end` (modparams `+0x10`) | `0x02321A80` (`@0x02000B14`) | `0x02300180` (`@0x02000B6C`) | `0x0230A360` (`@0x02000B6C`) |
| `OS_InitArenaLo` `bss_end` literal | `0x02005CE8` | `0x020058F4` | `0x02005910` |
| ITCM used (`0x01FF8000` base) | `0x14E0` | `0x02E0` | `0x02E0` |
| **ITCM FREE** (executable, safe) | **`0x6B20` (27,424 B)** at `0x01FF9500..0x01FFFF00` | **`0x7D20` (32,032 B)** at `0x01FF8300..0x01FFFF00` | **`0x7D20` (32,032 B)** at `0x01FF8300..0x01FFFF00` |
| DTCM used (`0x027C0000` base) | `0x0C60` | `0x0080` | `0x0080` |
| **DTCM FREE** (avoid top stack) | `0x027C0D00..0x027C2FFF` | `0x027C0100..0x027C2FFF` | `0x027C0100..0x027C2FFF` |

### Safe Patching Rules

1. **Do NOT place persistent code in `arm9.bin` trailing zero runs** (e.g., `AGYE 0x020CC2DC..0x020CCEE1`): those bytes lie inside `autoload_start..autoload_list`, which NitroSDK CRT0 clears as BSS after copying autoload sections.
2. **Executable QoL code -> ITCM:** Extend `autoload[0]` (or add a 3rd autoload entry) in `arm9.bin` and update `modparams.autoload_list` + NDS header `arm9_size` (`0x2C`). CRT0 loads it into ITCM (`0x01FF8000+`) automatically on boot, immune to BSS clear and heap allocations.
3. **Large RAM buffers (backlog circular buffer, Options state) -> bump `static_bss_end`:** Increase both the `modparams` word and the `OS_InitArenaLo` literal by `+0xE000` bytes (`BSS_BUMP` in `tools/arm9_patch.py`). The original `static_bss_end` address becomes dedicated zero-initialized RAM that the game heap will never allocate over.
4. **Small state bytes** are also in the bumped BSS region, in `OptionsState` of `asm/qol_options.c`. DTCM is not used.
5. **No `modparams` checksum / `secure_area_crc` impact:** NitroSDK `modparams` (`AGYE 0x02000B04`, `A2GE/YG3E 0x02000B5C`) has no checksum (only magic `0xDEC00621 0x2106C0DE`). NDS `secure_area_crc` (`0x06C`) covers only `arm9[0x000..0x7FF]`. Expanding `autoload[0]` (ITCM) and bumping `arm9_size` (`0x2C`), `autoload_list`, or `static_bss_end` only requires recomputing the NDS header CRC16 (`0x15E`).
6. **Footer:** The original ROMs have 12 bytes after `arm9.bin` that the header's `arm9_size` does not include: `0xDEC00621`, the offset of `modparams` in `arm9.bin`, and 0. `repack_rom_extended_arm9()` keeps them after the new `arm9.bin`. `modparams` does not move, so the offset stays correct.
