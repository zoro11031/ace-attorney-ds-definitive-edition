/*
 * Dialogue backlog. SELECT opens a list of the last 32 text boxes on the bottom
 * screen and pauses the game. The layout follows the backlog in The Great Ace
 * Attorney Chronicles: a dark screen, a name with each entry, and a scroll bar
 * with pointed ends. Text and name tags are the game's own, read from the card.
 */
#include "qol_common.h"
#include "qol_labels.h"

#define MAX_BOXES 32u
#define MAX_LINES 3u
#define MAX_CHARS 32u

typedef struct {
    u8 speaker;
    u8 lines;
    u8 len[MAX_LINES];
    u8 pad;
    u16 glyph[MAX_LINES][MAX_CHARS];
    u8 style[MAX_LINES][MAX_CHARS]; /* width - 1 | color << 5 */
} Box;

/* Tile rows 0..2 are the title bar, 3..20 the list, 21..23 the bottom bar. The
 * list has nine 16-pixel rows, and column 31 is the scroll bar. */
#define LIST_ROWS   9
#define TILE_TITLE  0u
#define TILE_LIST   96u
#define TILE_BAR    (TILE_LIST + (u32)LIST_ROWS * 64u)
#define TILE_BOTTOM (TILE_BAR + (u32)LIST_ROWS * 2u)
#define MAP_OFFSET  0x6800u
#define TILES_USED  ((TILE_BOTTOM + 96u) * 32u)
#define MAP_USED    (24u * 64u)
#define VRAM_USED   (MAP_OFFSET + MAP_USED)
#define THUMB       32 /* scroll bar thumb height */
#define TEXT_X      8
#define TEXT_RIGHT  247

typedef struct {
    u8 glyph[256];  /* card reads need 32-byte alignment */
    u8 tiles[3072]; /* three tile rows, 4bpp */
    u16 map[LIST_ROWS * 64]; /* list area of the tile map */
    u32 vram[VRAM_USED / 4u]; /* new contents before the screen opens, then the game's */
    u16 palette[48];          /* the same for BG_PALETTE_MAIN */
    Box box[MAX_BOXES];
    u8 first, count;
    u8 line, column; /* position of the last recorded character */
} Backlog;

#define LOG ((Backlog *)QOL_BACKLOG_STATE)
_Static_assert(0x3000u + sizeof(Backlog) <= QOL_STATE_SIZE, "BSS_BUMP is too small");
_Static_assert(__builtin_offsetof(Backlog, vram) <= 0x2000u &&
               __builtin_offsetof(Backlog, box) >= 0x2000u + OBJ_IMAGE_SIZE, "OBJ_IMAGE must be inside vram");
_Static_assert(__builtin_offsetof(Backlog, first) >= 0xA080u, "the OBJ backup must end before `first`");

#define REG_BLDCNT      (*(volatile u16 *)0x04000050u)
/* The scroll registers are write-only. The game copies these values to them, X then Y,
 * once per frame. The offset from the DISPCNT copy is the same in all three games. */
#define SHADOW_BG0_OFFSET ((const volatile u16 *)(SHADOW_DISPCNT_MAIN_ADDR - 0x48u))
#define BG_PALETTE_SUB  ((volatile u16 *)0x05000400u)
#define OBJ_PALETTE_SUB ((volatile u16 *)0x05000600u)

#define OS_WAIT_VBLANK() ((void (*)(u32, u32))OS_WAIT_IRQ_ADDR)(1u, 1u)
#define READ_KEYS()      ((void (*)(void))READ_KEYS_ADDR)()
#define READ_TOUCH()     ((void (*)(void))READ_TOUCH_ADDR)()
#define SOUND_MAIN()     ((void (*)(void))SOUND_MAIN_ADDR)()
#define READ_CARD(dst, offset, size) \
    ((void (*)(void *, u32, u32))READ_DATA_BIN_ADDR)(dst, offset, size)

static Box *box_at(u32 i) { return &LOG->box[(LOG->first + i) % MAX_BOXES]; }

/* Replaces the call that draws one character of a message. */
void qol_backlog_char(u8 *msg) {
    const volatile s16 *x = (const volatile s16 *)(msg + 36);
    s32 left = *x;
    ((void (*)(u8 *))DRAW_CHAR_ADDR)(msg);
    u32 column = *(u16 *)(msg + 32), line = *(u16 *)(msg + 38);
    if (msg[0x2C] || line >= MAX_LINES || column >= MAX_CHARS || !qol_extras_on()) return;

    Backlog *log = LOG;
    if (!log->count || line < log->line || (line == log->line && column <= log->column)) {
        if (log->count < MAX_BOXES) log->count++;
        else log->first = (log->first + 1u) % MAX_BOXES;
        Box *box = box_at(log->count - 1u);
        box->speaker = msg[0x60] & 0x7Fu;
        box->len[0] = box->len[1] = box->len[2] = 0;
    }
    log->line = (u8)line;
    log->column = (u8)column;
    Box *box = box_at(log->count - 1u);
    u32 n = box->len[line]++, width = (u32)(*x - left - 1);
    box->lines = (u8)(line + 1u);
    box->glyph[line][n] = *(u16 *)(msg + 20);
    box->style[line][n] = (u8)((width < 32u ? width : 15u) | (u32)msg[0x50] << 5);
}

/* ---- drawing into LOG->tiles ----
 * draw_row() and draw_list_map() only write to main RAM. show_row() and
 * show_list_map() copy the result to `vram`: LOG->vram before the screen opens,
 * then BG_VRAM_MAIN. The copy takes less than one VBlank. */

static void put(s32 x, s32 y, u32 color) {
    u8 *p = &LOG->tiles[(y >> 3) * 1024 + (x >> 3) * 32 + (y & 7) * 4 + ((x & 7) >> 1)];
    *p = (u8)((x & 1) ? (*p & 0x0Fu) | color << 4 : (*p & 0xF0u) | color);
}

static void copy_tiles(volatile u16 *vram, u32 tile, const u8 *src, u32 count) {
    copy_words(vram + tile * 16u, src, count * 8u);
}

/* Colors 1..12 of the list palette are the game's text colors. */
enum { L_STRIPE = 13, L_RULE = 14 };
enum { C_WHITE = 1, C_BROWN, C_LIGHT, C_TAB, C_EDGE, C_BROWN_INK, C_TAB_INK = C_BROWN_INK + 3,
       C_STRIPE = C_TAB_INK + 3, C_TRACK };

static void draw_glyph(s32 x, u32 glyph, u32 style) {
    u8 *src = LOG->glyph;
    READ_CARD(src, (glyph <= 255u ? FONT_LATIN_OFFSET : FONT_OFFSET) + glyph * 128u, 128u);
    for (s32 i = 0; i < 256; i++) {
        s32 gx = i & 15, gy = i >> 4;
        u32 c = src[(gy & 8) * 8 + (gx & 8) * 4 + (gy & 7) * 4 + (gx & 7) / 2];
        c = (gx & 1) ? c >> 4 : c & 15u;
        if (c && x + gx <= TEXT_RIGHT) put(x + gx, gy, c + (style >> 5) * 3u);
    }
}

/* Position of a speaker's 48x16 tag in the name tag sheet, or -1 for no tag. */
static s32 tag_index(u32 speaker) {
#ifdef SPEAKER_TAGS_ADDR
    u32 tag = ((const u32 *)SPEAKER_TAGS_ADDR)[speaker];
    /* Same test as the game: this name is hidden until the story reveals it. */
    if (tag == 26u && !((u32 (*)(u32, u32))TEST_FLAG_ADDR)(0, 248u)) tag = 50u;
    return tag == 49u ? -1 : (s32)tag;
#else
    return speaker ? (s32)speaker : -1;
#endif
}

static s32 total_rows(void) {
    s32 n = 0;
    for (u32 i = 0; i < LOG->count; i++) n += box_at(i)->lines + 1;
    return n;
}

/* Draw one row of the list: a name tag row, a line of text, or nothing. */
static void draw_row(s32 row) {
    u8 *tiles = LOG->tiles;
    u32 i = 0;
    for (u32 n = 0; n < 2048u; n++) tiles[n] = (n & 4u) ? L_STRIPE * 0x11u : 0;
    while (i < LOG->count && row > box_at(i)->lines) row -= box_at(i++)->lines + 1;
    if (i < LOG->count) {
        const Box *box = box_at(i);
        if (row == 0) {
            s32 tag = tag_index(box->speaker);
            for (s32 x = TEXT_X; x <= TEXT_RIGHT; x++) put(x, 12, L_RULE);
            if (tag >= 0) {
                u32 src = NAME_TAGS_OFFSET + (u32)tag % 5u * 192u + (u32)tag / 5u * 2048u;
                for (s32 y = 0; y < 16; y++) { /* two pixels up, clear of the text */
                    if (!(y & 7)) READ_CARD(LOG->glyph, src + (u32)y * 128u, 192u);
                    for (s32 x = 0; x < 48; x++) {
                        u32 c = LOG->glyph[(x >> 3) * 32 + (y & 7) * 4 + ((x & 7) >> 1)];
                        if (y >= 2) put(x + TEXT_X, y - 2, (x & 1) ? c >> 4 : c & 15u);
                    }
                }
                for (s32 x = TEXT_X; x < TEXT_X + 96; x++) put(x / 2 + TEXT_X / 2, 14 + (x & 1), 0);
            }
        } else {
            s32 x = TEXT_X;
            for (u32 n = 0; n < box->len[row - 1]; n++) {
                u32 style = box->style[row - 1][n];
                draw_glyph(x, box->glyph[row - 1][n], style);
                x += (s32)(style & 31u) + 1;
            }
        }
    }
}

static void show_row(volatile u16 *vram, s32 row) {
    copy_tiles(vram, TILE_LIST + (u32)row % (u32)LIST_ROWS * 64u, LOG->tiles, 64u);
}

static s32 tag_row(s32 row) {
    for (u32 i = 0; i < LOG->count && row >= 0; i++) {
        if (row == 0) return tag_index(box_at(i)->speaker) >= 0;
        row -= box_at(i)->lines + 1;
    }
    return 0;
}

/* The scroll bar uses the third tile row, which draw_row() does not. */
#define BAR_TILES (LOG->tiles + 2048)

static void draw_list_map(s32 top, s32 total) {
    u16 *map = LOG->map;
    for (s32 r = 0; r < LIST_ROWS * 2; r++) {
        s32 row = top + r / 2, tagged = tag_row(row);
        u32 tile = TILE_LIST + (u32)(row % LIST_ROWS) * 64u + (u32)(r & 1) * 32u;
        for (u32 x = 0; x < 31u; x++) {
            u32 bank = tagged && x >= 1u && x <= 6u ? 1u : 0u;
            map[r * 32 + (s32)x] = (u16)((tile + x) | bank << 12);
        }
        map[r * 32 + 31] = (u16)((TILE_BAR + (u32)r) | 2u << 12);
    }

    s32 height = LIST_ROWS * 16, y0 = 0, y1 = -1;
    if (total > LIST_ROWS) {
        /* ARMv5 has no divide instruction and the quotient is at most 112. */
        s32 rest = (height - THUMB) * top;
        while ((rest -= total - LIST_ROWS) >= 0) y0++;
        y1 = y0 + THUMB - 1;
    }
    for (s32 y = 0; y < height; y++) {
        u32 stripe = (y & 1) ? C_STRIPE : 0;
        s32 end = y - y0 < y1 - y ? y - y0 : y1 - y;
        for (s32 x = 0; x < 8; x++) {
            s32 from = x < 4 ? 3 - x : x - 4; /* distance from the center */
            u32 c = total > LIST_ROWS && from == 0 ? C_TRACK : stripe;
            if (y >= y0 && y <= y1 && from <= end) c = from == end || from == 3 ? C_WHITE : C_BROWN;
            /* put() lays tiles out 32 per row; the bar is a single column. */
            u8 *p = &BAR_TILES[y * 4 + (x >> 1)];
            *p = (u8)((x & 1) ? (*p & 0x0Fu) | c << 4 : (*p & 0xF0u) | c);
        }
    }
}

static void show_list_map(volatile u16 *vram) {
    copy_tiles(vram, TILE_BAR, BAR_TILES, (u32)LIST_ROWS * 2u);
    copy_words(vram + MAP_OFFSET / 2u + 3u * 32u, LOG->map, LIST_ROWS * 32u);
}

static void draw_label(s32 x0, s32 y0, u32 label, u32 ink) {
    const u32 *pixels = label_cell(label);
    for (s32 y = 0; y < 24; y++) {
        for (s32 x = 0; x < 64; x++) {
            u32 v = pixels[y * 4 + x / 16] >> ((x & 15) * 2) & 3u;
            if (v && y + y0 >= 0 && y + y0 < 24) put(x + x0, y + y0, ink + v - 1u);
        }
    }
}

/* The title tab and Back plate copy the Court Record screen. */
static void draw_frame(volatile u16 *vram) {
    for (s32 y = 0; y < 24; y++) {
        for (s32 x = 0; x < 256; x++) {
            s32 edge = x < 65 ? 9 : x < 72 ? x - 56 : 16;
            put(x, y, y < edge ? C_LIGHT : y == edge || y == 23 ? C_EDGE : C_TAB);
        }
    }
    draw_label(0, 3, LABEL_BACKLOG, C_TAB_INK);
    copy_tiles(vram, TILE_TITLE, LOG->tiles, 96u);

    for (s32 y = 0; y < 24; y++) {
        for (s32 x = 0; x < 256; x++) {
            s32 cut = x < 66 ? 0 : x - 65; /* cut corner of the plate */
            u32 c = y < 8 ? ((y & 1) ? C_STRIPE : 0) : C_LIGHT;
            if (x <= 77 && y >= cut) {
                c = x == 0 || x == 77 || y == cut || y == 23 ? C_WHITE
                  : x == 1 || x == 76 || y == cut + 1 || y == 22 ? C_EDGE : C_BROWN;
            }
            put(x, y, c);
        }
    }
    draw_label(6, 0, LABEL_BACK, C_BROWN_INK);
    copy_tiles(vram, TILE_BOTTOM, LOG->tiles, 96u);

    volatile u16 *map = vram + MAP_OFFSET / 2u;
    for (u32 i = 0; i < 96u; i++) {
        map[i] = (u16)((TILE_TITLE + i) | 2u << 12);
        map[21u * 32u + i] = (u16)((TILE_BOTTOM + i) | 2u << 12);
    }
}

static const u16 FRAME_PALETTE[16] = {
    0, RGB15(31, 31, 31), RGB15(15, 6, 0), RGB15(27, 27, 27), RGB15(11, 11, 11), RGB15(6, 6, 6),
    RGB15(11, 3, 0), RGB15(22, 17, 14), RGB15(31, 31, 31), /* ink on brown */
    RGB15(6, 6, 6), RGB15(19, 19, 19), RGB15(31, 31, 31),  /* ink on gray */
    RGB15(3, 3, 3), RGB15(12, 12, 12), 0, 0,
};

static s32 clamp(s32 v, s32 max) { return v > max ? (max < 0 ? 0 : max) : v < 0 ? 0 : v; }

/* Exchange the contents of VRAM and the palette with LOG. Takes less than one VBlank. */
static void swap_screen(void) {
    swap_words(BG_VRAM_MAIN, LOG->vram, TILES_USED / 4u);
    swap_words(BG_VRAM_MAIN + MAP_OFFSET / 2u, LOG->vram + MAP_OFFSET / 4u, MAP_USED / 4u);
    swap_words(BG_PALETTE_MAIN, LOG->palette, 24u);
}

/* READ_TOUCH() calls the function of each enabled touch area of the scene, for example
 * the Court Record button. Turn the areas in `mask` off or on and return their mask. */
static u32 set_touch_areas(u32 mask, u32 on) {
    volatile u8 *area = (volatile u8 *)G_TOUCH_ADDR + 16;
    u32 changed = 0;
    for (u32 i = 0; i < 32u; i++, area += 16) {
        if (!(mask >> i & 1u) || (area[0] & 1u) == on) continue;
        area[0] ^= 1u;
        changed |= 1u << i;
    }
    return changed;
}

/* The game reads the keys and the touch state after run_backlog() returns. Wait until
 * everything that was held is released, so that it has no effect in the scene. */
static void wait_for_release(void) {
    const volatile u8 *touch = (const volatile u8 *)G_TOUCH_ADDR;
    u32 keys = KEYS_HELD;
    while ((KEYS_HELD & keys) || touch[0]) {
        if (LID_CLOSED) break;
        SOUND_MAIN();
        OS_WAIT_VBLANK();
        READ_TOUCH();
        READ_KEYS();
        keys &= KEYS_HELD;
    }
    KEYS_PRESSED = 0;
    KEYS_REPEAT = 0;
}

static void run_backlog(void) {
    Backlog *log = LOG;
    u32 dispcnt = REG_DISPCNT;
    u16 bg0cnt = REG_BG0CNT, bldcnt = REG_BLDCNT;
    s32 total = total_rows(), max = clamp(total - LIST_ROWS, total);
    s32 top = max, target = max, drawn = -1, drag_y = -1, drag_top = 0, repeat = 0;

    u32 touch_areas = set_touch_areas(~0u, 0);

    /* Draw the first page in main RAM. The scene stays visible until it is complete. */
    volatile u16 *page = (volatile u16 *)log->vram;
    copy_u16(log->palette, OBJ_PALETTE_SUB, 16u);
    log->palette[0] = 0;
    log->palette[L_STRIPE] = RGB15(3, 3, 3);
    log->palette[L_RULE] = RGB15(12, 12, 12);
    copy_u16(log->palette + 16, BG_PALETTE_SUB, 16u);
    copy_u16(log->palette + 32, FRAME_PALETTE, 16u);
    draw_frame(page);
    for (s32 r = 0; r < LIST_ROWS; r++) {
        draw_row(top + r);
        show_row(page, top + r);
    }
    draw_list_map(top, total);
    show_list_map(page);
    OS_WAIT_VBLANK();
    REG_BG0CNT = (MAP_OFFSET / 0x800u) << 8; /* 4bpp, 32x32, tiles at +0 */
    REG_BG0HOFS = 0;
    REG_BG0VOFS = 0;
    REG_BLDCNT = 0;
    REG_DISPCNT = 0x00010100u; /* BG0 as text, no 3D, no OBJ */
    swap_screen();
    play_se(SE_DECIDE);

    const volatile u8 *touch = (const volatile u8 *)G_TOUCH_ADDR;
    for (;;) {
        SOUND_MAIN();
        OS_WAIT_VBLANK();
        if (drawn >= 0) {
            show_row(BG_VRAM_MAIN, drawn);
            show_list_map(BG_VRAM_MAIN);
            drawn = -1;
        }
        READ_TOUCH();
        READ_KEYS();
        u32 pressed = KEYS_PRESSED, held = KEYS_HELD;
        if ((pressed & (KEY_B | KEY_SELECT)) || touch_in_rect(0, 168, 78, 24) || LID_CLOSED) break;

        /* Repeat a held direction after 16 frames, every fourth frame. */
        u32 keys = pressed;
        repeat = held & (KEY_UP | KEY_DOWN | KEY_LEFT | KEY_RIGHT | KEY_L | KEY_R) ? repeat + 1 : 0;
        if (repeat > 16 && !(repeat & 3)) keys = held;
        s32 step = 0;
        if (keys & KEY_UP) step = -1;
        if (keys & KEY_DOWN) step = 1;
        if (keys & (KEY_LEFT | KEY_L)) step = 1 - LIST_ROWS;
        if (keys & (KEY_RIGHT | KEY_R)) step = LIST_ROWS - 1;
        s32 next = clamp(target + step, max);

        /* Drag the list, or the scroll bar at the right edge. */
        s32 x = *(const volatile u16 *)(touch + 2), y = *(const volatile u16 *)(touch + 4);
        if (touch[0] == 4 && y >= 24 && y < 168) {
            drag_y = y;
            drag_top = x >= 236 ? -1 : target;
        } else if (touch[0] != 1 && touch[0] != 4) {
            drag_y = -1;
        }
        if (drag_y >= 0) {
            next = drag_top < 0 ? clamp((y - 24 - THUMB / 2) * max / (LIST_ROWS * 16 - THUMB), max)
                                : clamp(drag_top + (drag_y - y) / 16, max);
        } else if (next != target && (pressed & keys)) {
            play_se(SE_CURSOR);
        }
        target = next;

        if (top != target) { /* one row per frame */
            drawn = top < target ? ++top + LIST_ROWS - 1 : --top;
            draw_row(drawn);
            draw_list_map(top, total);
        }
    }
    play_se(SE_CANCEL);

    OS_WAIT_VBLANK();
    REG_BG0CNT = bg0cnt;
    REG_BG0HOFS = SHADOW_BG0_OFFSET[0];
    REG_BG0VOFS = SHADOW_BG0_OFFSET[1];
    REG_BLDCNT = bldcnt;
    REG_DISPCNT = dispcnt;
    swap_screen();
    wait_for_release();
    set_touch_areas(touch_areas, 1);
}

/* g_main+8: 3 = trial, 4 = investigation, 5 = testimony, 6 = cross-examination.
 * g_main+70 is nonzero during a screen fade. */
void backlog_vblank(void) {
    u32 mode = G_MAIN_U8(8);
    if (mode < 3u) LOG->count = 0; /* title screen */
    if (mode < 3u || mode > 6u || !(KEYS_PRESSED & KEY_SELECT)) return;
    if (G_MAIN_U8(70) || G_MAIN_U8(71) || !LOG->count || !qol_extras_on()) return;
    if (*(const volatile u8 *)G_TOUCH_ADDR) return; /* the game must see the end of a touch */
    run_backlog();
}
