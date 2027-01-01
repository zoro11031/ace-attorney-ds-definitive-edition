/* Title-screen Options button, Options screen, and text speed hook. */
#include "qol_common.h"
#define QOL_LABEL_DATA
#include "qol_labels.h"
#include "qol_generated.h" /* ROM art and opcode table, made by tools/arm9_patch.py */

typedef struct {
    u8 text_speed;    /* SPEED_* */
    u8 extras_off;    /* 1 = Quality of Life is off        */
    u8 unlock_all;    /* 1 = every episode can be selected */
    u8 screen;        /* SCREEN_* */
    u8 row;           /* ROW_* under the cursor */
    u8 skip_off;      /* 1 = B skips only text that was read (read by qol_hooks.S) */
    u8 autoplay;      /* 1 = text boxes advance on their own */
    u8 auto_wait;     /* frames the current box has waited for a button */
    u8 draw;          /* DRAW_* requested this frame by the title menu */
    u8 shown;         /* DRAW_* whose pixels are in OBJ VRAM */
    u8 shown_values;  /* value_signature() of the loaded value labels */
    u8 shown_about;   /* row whose description is loaded */
    u8 button_y;
    u8 io;            /* IO_* */
    u8 io_tries;      /* frames the current transfer has waited for the card */
    u8 changed;       /* settings differ from the save file */
    u8 confirm_yes;   /* cursor of a warning */
    u8 press;         /* frames since the Options button was pressed */
    u8 tilt;          /* how far the pressed button has turned: 0 to 3 */
    u8 tiles_changed; /* OBJ_IMAGE differs from OBJ VRAM */
    const u16 *auto_box; /* script position of that box */
    u8 record[8];     /* save file record: "QOL", version, 3 settings, checksum */
    u32 save_words[2]; /* checksum and script tag of the save slot */
    u8 save_word;     /* the one that is read */
    u8 start_chapter; /* 1 = Continue starts the chapter from its beginning */
    u8 auto_record;   /* 1 = the Court Record was open in the last frame of the wait */
} OptionsState;

#define STATE ((OptionsState *)QOL_STATE_ADDR)
_Static_assert(__builtin_offsetof(OptionsState, skip_off) == 5, "used by qol_hooks.S");
_Static_assert(LABEL_CELL_SIZE <= QOL_HOTSPOT_STATE - (QOL_STATE_ADDR + 0x2600u), "LABEL_BUFFER is too small");

/* These values are stored in the save file. The labels use the same order. */
enum { SPEED_2X, SPEED_NORMAL, SPEED_INSTANT, SPEED_1_5X, SPEED_3X, SPEED_4X, SPEED_COUNT };
enum { SCREEN_TITLE, SCREEN_OPTIONS, SCREEN_CONFIRM, SCREEN_SAVING, SCREEN_OPENING, SCREEN_CHECK, SCREEN_VERSION };
enum { ROW_ENHANCED, ROW_SPEED, ROW_AUTOPLAY, ROW_SKIP, ROW_UNLOCK, ROW_COUNT };
enum { DRAW_NONE, DRAW_BUTTON, DRAW_SCREEN, DRAW_CONFIRM, DRAW_VERSION };
enum { IO_NOT_LOADED, IO_TRANSFER, IO_IDLE };
enum { CARD_PENDING, CARD_OK, CARD_ERROR };

/* The games use 0x00..0x47 for a header and 0x80 onward for save slots. */
#define SAVE_OFFSET 0x70u
#define CARD_LOCK()    (((u32 (*)(void))CARD_LOCK_ADDR)())
#define CARD_UNLOCK()  (((void (*)(void))CARD_UNLOCK_ADDR)())
/* Call once per frame until the result is not 0: 1 = done, -1 = error. */
typedef s32 (*CardTransferFn)(void *buf, u32 len, u32 offset);
#define CARD_READ  ((CardTransferFn)CARD_READ_ADDR)
#define CARD_WRITE ((CardTransferFn)CARD_WRITE_ADDR)

/*
 * Title menu work: the active menu is work + work[MENU_INDEX_OFF] * 188. Its
 * buttons start at +28 (26 bytes each): 0 = New Game, 1 = Continue, 2 = the
 * unused language button, which holds the Options button position.
 */
typedef struct {
    u8  pad0[4];
    u8  selected;
    u8  hidden;
    u8  pad6[2];
    s16 x;
    s16 y;
    u8  pad12[14];
} MenuButton;

#define BTN_CONTINUE 1u
#define BTN_OPTIONS  2u
#define MENU_CURSOR  G_MAIN_U8(0x23)
/* work[MENU_INDEX_OFF - 8] is the state of the cursor frame, and the next byte
 * asks it to appear. The menu accepts input once the frame is in place. */
#define MENU_READY   2u

/* Options screen layout */
#define ROW_Y(row)  (4 + (row) * 26)
#define ROW_H       24
#define ABOUT_Y     134 /* description of the selected option, one or two lines */
#define NAME_X      0
#define PLATE_X     154
#define PLATE_W     72
#define ARROW_L_X   125
#define ARROW_R_X   223
#define BACK_Y      160 /* same place as on the episode select screen */

/* Warnings */
#define PANEL_Y     28
#define PANEL_H     80
#define CONFIRM_Y   124
#define YES_X       24
#define NO_X        136
#define CONFIRM_W   96

/* The title screen leaves the end of the 16 KB main OBJ VRAM and OAM unused. */
#define CELL_TILES   32u
#define TILE_BUTTON  320u /* 2 cells: the title button */
#define NAME_STRIDE  24u  /* the last 8 tiles of a cell are the blank first 8 of the next */
#define TILE_SPEED_2 0u   /* second cell of Text Speed: only the first 8 pixels are used */
#define TILE_SKIP_2  3u   /* second cell of Hold B to Skip: only the first 32 pixels are used */
#define TILE_ABOUT   19u  /* 4 cells. The last one is blank below line 24. */
#define TILE_NAMES   (TILE_ABOUT + 3u * CELL_TILES + NAME_STRIDE) /* 7 cells */
#define TILE_VALUES  (TILE_NAMES + 7u * NAME_STRIDE) /* 5 cells */
#define TILE_ART     440u /* right arrow, left arrow, Back tab */
#define TILE_WARNING 64u  /* 12 cells, then the 2 buttons; replaces the tiles above */
#define PAL_INK      15u
#define PAL_OUTLINE  14u
#define PAL_ARROW    13u
#define PAL_BACK     12u
#define OAM_FIRST    102u
#define OAM_COUNT    26u
#define AFFINE_GROUP 28u  /* parameters in OAM entries 112 to 115, next to unused OBJs */

_Static_assert(TILE_VALUES + 5u * NAME_STRIDE + 8u <= TILE_ART, "OBJ VRAM is full");

typedef void (*DrawQuadFn)(s32 x, s32 y, s32 w, s32 h, s32 depth, s32 image,
                           s32 u, s32 v, s32 src_w, s32 src_h,
                           s32 fade, s32 scale, s32 selected);
typedef void (*CursorFrameFn)(s32 x, s32 y, s32 w, s32 h, s32 animate);
#define DRAW_QUAD ((DrawQuadFn)DRAW_QUAD_ADDR)
#define CURSOR_FRAME ((CursorFrameFn)CURSOR_FRAME_ADDR)
#define HAS_SAVE() (((u32 (*)(void))HAS_SAVE_ADDR)() & 0xFFu)

/* Message work */
#define MSG_CUR     0x0Cu
#define MSG_SOUND   0x33u /* text sound, set by opcodes 0x0E and 0x30 */
#define SOUND_TYPEWRITER 2u
#define MSG_FLAG_ADVANCE 0x4000u /* the arrow button was touched */
#define AUTOPLAY_WAIT 90u /* frames */

/* Length of the frame delay at each speed, in twelfths of the original. */
static const u8 DELAY_TWELFTHS[SPEED_COUNT] = {6, 12, 0, 8, 4, 3};
/* The next speed on the Options screen, from slow to fast, and the previous one. */
static const u8 NEXT_SPEED[SPEED_COUNT] = {SPEED_3X, SPEED_1_5X, SPEED_NORMAL, SPEED_2X, SPEED_4X, SPEED_INSTANT};
static const u8 PREV_SPEED[SPEED_COUNT] = {SPEED_1_5X, SPEED_INSTANT, SPEED_4X, SPEED_NORMAL, SPEED_2X, SPEED_3X};

/* Draw a button plate with the game's own caps and a blank strip of the New
 * Game image. The label is an OBJ because no image contains the word. */
static void draw_button(s32 x, s32 y, s32 w, s32 angle, s32 selected) {
    DRAW_QUAD(x, y, 16, 32, 0x4000, 76, 0, 0, 16, 32, angle, 0x1000, selected);
    DRAW_QUAD(x + 16, y, w - 32, 32, 0x4000, 75, 0, 0, 8, 32, angle, 0x1000, selected);
    DRAW_QUAD(x + w - 16, y, -1, -1, 0x4000, 77, -1, -1, -1, -1, angle, 0x1000, selected); /* full image */
}

static void draw_plate(s32 x, s32 y, s32 w) {
    draw_button(x, y, w, 0, 0);
}

/* The same plate at any height. The 4-pixel top and bottom edges keep their size. */
static void draw_panel(s32 x, s32 y, s32 w, s32 h) {
    static const s16 src_y[3] = {0, 8, 28}, src_h[3] = {4, 16, 4};
    const s32 dst_y[3] = {y, y + 4, y + h - 4}, dst_h[3] = {4, h - 8, 4};
    for (u32 i = 0; i < 3; i++) {
        DRAW_QUAD(x, dst_y[i], 16, dst_h[i], 0x4000, 76, 0, src_y[i], 16, src_h[i], 0, 0x1000, 0);
        DRAW_QUAD(x + 16, dst_y[i], w - 32, dst_h[i], 0x4000, 75, 0, src_y[i], 8, src_h[i], 0, 0x1000, 0);
        DRAW_QUAD(x + w - 16, dst_y[i], 16, dst_h[i], 0x4000, 77, -1, src_y[i], -1, src_h[i], 0, 0x1000, 0);
    }
}

/* Unpack a label cell. tools/render_labels.py describes the format. */
const u32 *label_cell(u32 cell) {
    const u8 *src = LABEL_DATA + LABEL_OFFSETS[cell];
    u8 *out = (u8 *)LABEL_BUFFER;
    for (u32 n = 0, flags = 0; n < LABEL_CELL_SIZE; flags <<= 1) {
        if (!(flags & 0xFFu)) flags = (u32)*src++ << 8 | 0xFFu;
        if (flags & 0x8000u) {
            u32 length = (src[0] >> 1) + 2u, back = ((src[0] & 1u) << 8 | src[1]) + 1u;
            for (src += 2; length; length--, n++) out[n] = out[n - back];
        } else {
            out[n++] = *src++;
        }
    }
    return LABEL_BUFFER;
}

/* Expand the first tile columns of a 64x32 label cell into 4bpp tiles in OBJ_IMAGE. */
static void load_columns(u32 tile, u32 cell, u32 columns) {
    u16 *dst = (u16 *)OBJ_IMAGE + tile * 16u;
    const u32 *pixels = label_cell(cell);
    for (u32 t = 0; t < CELL_TILES; t++) {
        if ((t & 7u) >= columns) continue;
        for (u32 y = 0; y < 8; y++) {
            u32 bits = pixels[((t & ~7u) + y) * 4u + (t & 7u) / 2u] >> ((t & 1u) * 16u);
            for (u32 half = 0; half < 2; half++) {
                *dst++ = (u16)((bits & 3u) | ((bits & 0xCu) << 2) | ((bits & 0x30u) << 4) |
                               ((bits & 0xC0u) << 6));
                bits >>= 8;
            }
        }
    }
}

static void load_cell(u32 tile, u32 cell) { load_columns(tile, cell, 8); }

static void set_obj(u32 slot, u32 y, u32 x, u32 shape, u32 size, u32 tile, u32 pal) {
    volatile u16 *oam = SHADOW_OAM_MAIN + (OAM_FIRST + slot) * 4u;
    oam[0] = (u16)(y | (shape << 14));
    oam[1] = (u16)(x | (size << 14));
    oam[2] = (u16)(tile | (pal << 12));
}

/* The baseline of a cell is 18 lines below y. */
static void set_cell(u32 slot, u32 x, u32 y, u32 tile, u32 pal) {
    set_obj(slot, y, x, 1, 3, tile, pal);
}

static void hide_objs(void) {
    for (u32 i = 0; i < OAM_COUNT; i++) {
        SHADOW_OAM_MAIN[(OAM_FIRST + i) * 4u] = 0x0200u;
    }
}

static void load_palettes(void) {
    static const u16 text[2][3] = {
        {RGB15(25, 21, 19), RGB15(20, 13, 9), RGB15(15, 5, 0)},    /* PAL_INK: New Game text */
        {RGB15(2, 2, 2), RGB15(18, 18, 18), RGB15(31, 31, 31)},    /* PAL_OUTLINE */
    };
    static const u8 banks[2] = {PAL_INK, PAL_OUTLINE};
    for (u32 i = 0; i < 2; i++) {
        copy_u16(OBJ_PALETTE_MAIN + banks[i] * 16u + 1u, text[i], 3u);
    }
    copy_u16(OBJ_PALETTE_MAIN + PAL_ARROW * 16u, ART_ARROW_PALETTE, 16u);
    copy_u16(OBJ_PALETTE_MAIN + PAL_BACK * 16u, ART_BACK_PALETTE, 16u);
}

static u32 value_label(const OptionsState *st, u32 row) {
    if (row == ROW_ENHANCED) return st->extras_off ? LABEL_OFF : LABEL_ON;
    if (row == ROW_SPEED) return LABEL_2X + st->text_speed;
    if (row == ROW_AUTOPLAY) return st->autoplay ? LABEL_ON : LABEL_OFF;
    if (row == ROW_SKIP) return st->skip_off ? LABEL_READ : LABEL_ALL;
    return st->unlock_all ? LABEL_YES : LABEL_NO;
}

static u8 value_signature(const OptionsState *st) {
    return (u8)(st->text_speed | (st->extras_off << 3) | (st->unlock_all << 4) | (st->skip_off << 5) |
                (st->autoplay << 6));
}

static const u8 NAME_LABEL[ROW_COUNT] = {LABEL_ENHANCED, LABEL_SPEED, LABEL_AUTOPLAY, LABEL_SKIP, LABEL_UNLOCK};
static const u16 NAME_TILE[ROW_COUNT][2] = {
    {TILE_NAMES, TILE_NAMES + NAME_STRIDE},
    {TILE_NAMES + 2u * NAME_STRIDE, TILE_SPEED_2},
    {TILE_NAMES + 3u * NAME_STRIDE, 0},
    {TILE_NAMES + 4u * NAME_STRIDE, TILE_SKIP_2},
    {TILE_NAMES + 5u * NAME_STRIDE, TILE_NAMES + 6u * NAME_STRIDE},
};
static const struct { u8 columns, shape, size; } NAME_SECOND[ROW_COUNT] = {{8, 1, 3}, {1, 2, 1}, {0, 0, 0}, {4, 0, 2}, {8, 1, 3}};

/* Request DRAW_* for this frame. When the contents change, draw the new pixels in
 * OBJ_IMAGE here, because this takes longer than one VBlank. show_objs() copies them. */
static void request_draw(OptionsState *st, u32 draw) {
    u32 fresh = draw != st->shown;
    st->draw = (u8)draw;
    if (!st->shown) { /* the scenes use tiles that the game loads only before the title menu */
        copy_words(OBJ_BACKUP, OBJ_VRAM_MAIN, OBJ_IMAGE_SIZE / 4u);
        copy_u16(PALETTE_BACKUP, OBJ_PALETTE_MAIN + PAL_BACK * 16u, 64u);
    }
    if (fresh) { /* keep the tiles that the labels do not use */
        copy_words(OBJ_IMAGE, OBJ_BACKUP, OBJ_IMAGE_SIZE / 4u);
        st->tiles_changed = 1;
    }
    if (draw == DRAW_BUTTON) {
        for (u32 i = 0; fresh && i < 2; i++) load_cell(TILE_BUTTON + i * CELL_TILES, LABEL_OPTIONS + i);
        return;
    }
    if (draw == DRAW_CONFIRM || draw == DRAW_VERSION) {
        u32 text = draw == DRAW_CONFIRM ? LABEL_WARNING_1 : LABEL_VERSION_1;
        u32 buttons = draw == DRAW_CONFIRM ? LABEL_YES : LABEL_CONTINUE;
        for (u32 i = 0; fresh && i < 14; i++) {
            load_cell(TILE_WARNING + i * CELL_TILES, i < 12 ? text + i : buttons + i - 12u);
        }
        return;
    }
    if (fresh) {
        copy_u16((u16 *)OBJ_IMAGE + TILE_ART * 16u, ART_TILES, sizeof(ART_TILES) / 2u);
        for (u32 row = 0; row < ROW_COUNT; row++) {
            load_cell(NAME_TILE[row][0], NAME_LABEL[row]);
            if (NAME_SECOND[row].columns) load_columns(NAME_TILE[row][1], NAME_LABEL[row] + 1u, NAME_SECOND[row].columns);
        }
    }
    if (fresh || st->shown_values != value_signature(st)) {
        for (u32 row = 0; row < ROW_COUNT; row++) load_cell(TILE_VALUES + row * NAME_STRIDE, value_label(st, row));
        st->shown_values = value_signature(st);
        st->tiles_changed = 1;
    }
    if (fresh || st->shown_about != st->row) {
        for (u32 i = 0; i < 4; i++) load_cell(TILE_ABOUT + i * CELL_TILES, LABEL_ABOUT_ENHANCED + st->row * 4u + i);
        st->shown_about = st->row;
        st->tiles_changed = 1;
    }
}

/* VBlank only: copy OBJ_IMAGE when it changed, then place the OBJs. */
static void show_objs(OptionsState *st) {
    if (st->draw != st->shown) {
        hide_objs();
        load_palettes();
        st->shown = st->draw;
    }
    if (st->tiles_changed) {
        copy_words(OBJ_VRAM_MAIN, OBJ_IMAGE, OBJ_IMAGE_SIZE / 4u);
        st->tiles_changed = 0;
    }
    if (st->draw == DRAW_BUTTON) {
        for (u32 i = 0; i < 2; i++) {
            set_cell(i, 64u + i * 64u, st->button_y + 5u, TILE_BUTTON + i * CELL_TILES, PAL_INK);
        }
        if (st->tilt) {
            /* Shorten the label by the cosine of the plate's angle. */
            static const u16 inverse_height[3] = {280, 383, 828}; /* 8.8 fixed point */
            static const s16 label_y[3] = {5, 3, -1};
            volatile u16 *oam = SHADOW_OAM_MAIN + OAM_FIRST * 4u;
            volatile u16 *affine = SHADOW_OAM_MAIN + AFFINE_GROUP * 16u + 3u;
            affine[0] = 0x100u;
            affine[4] = 0;
            affine[8] = 0;
            affine[12] = inverse_height[st->tilt - 1u];
            for (u32 i = 0; i < 2; i++) {
                oam[i * 4u] = (u16)(((st->button_y + label_y[st->tilt - 1u]) & 0xFF) | 0x4100u);
                oam[i * 4u + 1u] |= AFFINE_GROUP << 9;
            }
        }
        return;
    }
    if (st->draw == DRAW_CONFIRM || st->draw == DRAW_VERSION) {
        for (u32 i = 0; i < 14; i++) {
            u32 tile = TILE_WARNING + i * CELL_TILES;
            if (i < 12) {
                set_cell(i, (i % 4u) * 64u, PANEL_Y + 5u + (i / 4u) * 22u, tile, PAL_INK);
            } else {
                set_cell(i, (i == 12 ? YES_X : NO_X) + 16u, CONFIRM_Y + 3u, tile, PAL_INK);
            }
        }
        return;
    }
    for (u32 row = 0; row < ROW_COUNT; row++) {
        set_cell(row * 3u, NAME_X, ROW_Y(row) - 1u, NAME_TILE[row][0], PAL_OUTLINE);
        if (NAME_SECOND[row].columns) {
            set_obj(row * 3u + 1u, ROW_Y(row) - 1u, NAME_X + 64u, NAME_SECOND[row].shape, NAME_SECOND[row].size, NAME_TILE[row][1], PAL_OUTLINE);
        }
        set_cell(row * 3u + 2u, PLATE_X + 4u, ROW_Y(row) - 1u, TILE_VALUES + row * NAME_STRIDE, PAL_INK);
    }
    for (u32 i = 0; i < 4; i++) set_cell(22u + i, NAME_X + i * 64u, ABOUT_Y, TILE_ABOUT + i * CELL_TILES, PAL_OUTLINE);
    set_obj(15, ROW_Y(st->row) - 4u, ARROW_L_X, 0, 2, TILE_ART + 16u, PAL_ARROW);
    set_obj(16, ROW_Y(st->row) - 4u, ARROW_R_X, 0, 2, TILE_ART, PAL_ARROW);
    for (u32 i = 0; i < 5; i++) {
        set_obj(17u + i, BACK_Y, i * 16u, 2, 2, TILE_ART + 32u + i * 8u, PAL_BACK);
    }
}

/* 1 when the backlog and the Examine icons are on. */
u32 qol_extras_on(void) {
    return !STATE->extras_off;
}

/* Replaces IsMessageRead() where the game sets the flag that lets B skip a message. */
u32 qol_message_read(u32 flags, u32 id) {
    /* System messages are below 128, and 0xFFFF is no message. */
    if (!STATE->skip_off && id >= 128u && id < 0xFFFFu) return 1u;
    return ((u32 (*)(u32, u32))MESSAGE_READ_ADDR)(flags, id);
}

/*
 * Replaces the script handler that waits for a button at the end of a text box.
 * With Autoplay on, press the button after a pause. Choices and cross-examination
 * statements use other opcodes, so they still wait for the player.
 */
u32 qol_page_wait(u8 *msg) {
    OptionsState *st = STATE;
    volatile u32 *flags = (volatile u32 *)msg;
    const u16 *const volatile *cur = (const u16 *const volatile *)(msg + MSG_CUR);
    const u16 *box = *cur;
    u8 record = G_MAIN_U8(8) == 7u; /* Court Record. Start again when it closes. */
    if (st->auto_box != box || st->auto_record != record) {
        st->auto_box = box;
        st->auto_record = record;
        st->auto_wait = 0;
    }
    u32 advance = st->autoplay && ++st->auto_wait >= AUTOPLAY_WAIT;
    if (advance) {
        st->auto_wait = AUTOPLAY_WAIT;
        *flags |= MSG_FLAG_ADVANCE;
    }
    u32 result = ((u32 (*)(u8 *))ORIG_PAGE_WAIT_ADDR)(msg);
    if (*cur != box) st->auto_box = 0; /* the same box can be shown again, and waits again */
    else if (advance) *flags &= ~MSG_FLAG_ADVANCE; /* not accepted, for example in a menu */
    return result;
}

/* 1 when the text box that contains `cur` stays until the player presses a
 * button or makes a choice. Other boxes advance after fixed pauses. */
static u32 box_waits_for_player(const volatile u16 *cur) {
    for (u32 i = 0; i < 1024u; i++) {
        u32 code = *cur++;
        if (code >= 128u) continue;
        switch (code) {
        case 0x02: case 0x07: case 0x08: case 0x09: case 0x0A: case 0x2D:
            return 1;
        case 0x0D: case 0x15: case 0x2C: case 0x2E: case 0x45: /* end, hold, jump, next box */
            return 0;
        }
        cur += OPCODE_ARG_COUNTS[code];
    }
    return 0;
}

/*
 * Called from the patched MessageWork_Update text speed lookup.
 * Input: r0 = msg->text_speed. Returns the frame delay per character.
 * Two kinds of text keep the original speed: boxes that advance on their own,
 * because their pauses are timed to the music and the animation, and the date and
 * location cards, which are typed with one click per letter.
 */
u32 qol_text_speed(u32 speed_idx, const u8 *msg) {
    const volatile u16 *cur = *(const volatile u16 *const *)(msg + MSG_CUR);
    u32 mode = STATE->text_speed;
    if (msg[MSG_SOUND] == SOUND_TYPEWRITER || !box_waits_for_player(cur)) mode = SPEED_NORMAL;
    u32 delay = speed_idx < 16u ? ((const u32 *)EN_SPEED_TABLE_ADDR)[speed_idx] & 0xFFu : speed_idx;
    /* Spread the fraction of a frame over consecutive characters. A delay of 0 draws the
     * next character in the same frame. */
    u32 step = delay * DELAY_TWELFTHS[mode], position = ((u32)cur >> 1) % 12u;
    return (position + 1u) * step / 12u - position * step / 12u;
}

/* Replaces GetUnlockedEpisodeCount(). */
u32 qol_unlocked_episodes(void) {
    if (!STATE->unlock_all) return G_MAIN_U8(UNLOCKED_EP_OFF) >> 4;
    return EPISODE_COUNT;
}

static u8 record_checksum(const u8 *r) {
    u8 sum = 0x5A;
    for (u32 i = 0; i < 7; i++) sum = (u8)(sum * 3u + r[i]);
    return sum;
}

/* Read or write the save chip. Call once per frame with the same arguments until the
 * result is not CARD_PENDING. The next call then starts a new transfer. */
static u32 transfer(OptionsState *st, CardTransferFn function, void *buf, u32 len, u32 offset) {
    u32 status = CARD_ERROR;
    if (st->io == IO_TRANSFER || CARD_LOCK()) {
        st->io = IO_TRANSFER;
        s32 result = function(buf, len, offset);
        if (result == 0) return CARD_PENDING;
        CARD_UNLOCK();
        if (result > 0) status = CARD_OK;
    } else if (++st->io_tries <= 120u) { /* 2 seconds */
        return CARD_PENDING;
    }
    st->io = IO_IDLE;
    st->io_tries = 0;
    return status;
}

/* Returns 1 when finished. After an error the settings keep their defaults. */
static u32 load_settings(OptionsState *st) {
    if (st->io == IO_NOT_LOADED) { /* the defaults that are not 0 */
        st->text_speed = SPEED_NORMAL;
        st->skip_off = 1;
    }
    u32 status = transfer(st, CARD_READ, st->record, sizeof(st->record), SAVE_OFFSET);
    const u8 *r = st->record;
    if (status == CARD_OK && r[0] == 'Q' && r[1] == 'O' && r[2] == 'L' && r[3] == 1 && r[7] == record_checksum(r) &&
        r[4] < SPEED_COUNT) {
        st->text_speed = r[4];
        st->extras_off = r[5] != 0;
        st->unlock_all = r[6] & 1u;
        st->skip_off = (r[6] >> 1) & 1u;
        st->autoplay = (r[6] >> 2) & 1u;
    }
    return status != CARD_PENDING;
}

/* Returns 1 when finished. After an error `changed` stays set, so the settings are
 * written the next time the player leaves the Options screen. */
static u32 save_settings(OptionsState *st) {
    if (st->io == IO_IDLE) {
        u8 *r = st->record;
        r[0] = 'Q'; r[1] = 'O'; r[2] = 'L'; r[3] = 1;
        r[4] = st->text_speed; r[5] = st->extras_off; r[6] = (u8)(st->unlock_all | (st->skip_off << 1) | (st->autoplay << 2));
        r[7] = record_checksum(r);
    }
    u32 status = transfer(st, CARD_WRITE, st->record, sizeof(st->record), SAVE_OFFSET);
    if (status == CARD_OK) st->changed = 0;
    return status != CARD_PENDING;
}

/* Runs every VBlank just before the main OAM copy. */
void qol_vblank(void) {
    OptionsState *st = STATE;
    if (st->draw) {
        show_objs(st);
        st->draw = DRAW_NONE;
    } else if (st->shown) {
        hide_objs();
        copy_words(OBJ_VRAM_MAIN, OBJ_BACKUP, OBJ_IMAGE_SIZE / 4u);
        copy_u16(OBJ_PALETTE_MAIN + PAL_BACK * 16u, PALETTE_BACKUP, 64u);
        st->shown = 0;
    }
    if (hotspot_vblank) hotspot_vblank();
    if (backlog_vblank) backlog_vblank();
}

static void change_value(OptionsState *st, u32 forward) {
    if (st->row == ROW_ENHANCED) {
        st->extras_off ^= 1u;
    } else if (st->row == ROW_SPEED) {
        st->text_speed = (forward ? NEXT_SPEED : PREV_SPEED)[st->text_speed];
    } else if (st->row == ROW_AUTOPLAY) {
        st->autoplay ^= 1u;
        if (st->autoplay) st->text_speed = SPEED_NORMAL;
    } else if (st->row == ROW_SKIP) {
        st->skip_off ^= 1u;
    } else {
        if (!st->unlock_all) {
            st->screen = SCREEN_CONFIRM;
            st->confirm_yes = 0;
            play_se(SE_DECIDE);
            return;
        }
        st->unlock_all = 0;
    }
    st->changed = 1;
    play_se(SE_CURSOR);
}

static void update_options_screen(OptionsState *st) {
    u32 keys = KEYS_PRESSED;
    if ((keys & (KEY_B | KEY_START | KEY_SELECT)) || touch_in_rect(0, BACK_Y, 80, 32)) {
        play_se(SE_CANCEL);
        st->screen = SCREEN_SAVING;
    } else if (keys & (KEY_RIGHT | KEY_A)) {
        change_value(st, 1);
    } else if (keys & KEY_LEFT) {
        change_value(st, 0);
    } else if (keys & (KEY_UP | KEY_DOWN)) {
        st->row = (u8)((st->row + ((keys & KEY_DOWN) ? 1u : ROW_COUNT - 1u)) % ROW_COUNT);
        play_se(SE_CURSOR);
    } else {
        for (u32 row = 0; row < ROW_COUNT; row++) {
            if (!touch_in_rect(0, ROW_Y(row), 256, ROW_H)) continue;
            u32 same_row = row == st->row;
            st->row = (u8)row;
            if (touch_in_rect(PLATE_X, ROW_Y(row), 256 - PLATE_X, ROW_H)) {
                change_value(st, 1);
            } else if (same_row && touch_in_rect(ARROW_L_X, ROW_Y(row), PLATE_X - ARROW_L_X, ROW_H)) {
                change_value(st, 0);
            } else if (!same_row) {
                play_se(SE_CURSOR);
            }
            break;
        }
    }
}

/* Input of a warning. The answer is the button that was selected in this frame. */
enum { ANSWER_NONE, ANSWER_LEFT, ANSWER_RIGHT };
static u32 update_warning(OptionsState *st) {
    u32 keys = KEYS_PRESSED;
    if (touch_in_rect(YES_X, CONFIRM_Y, CONFIRM_W, 32) || ((keys & KEY_A) && st->confirm_yes)) return ANSWER_LEFT;
    if (touch_in_rect(NO_X, CONFIRM_Y, CONFIRM_W, 32) || (keys & (KEY_A | KEY_B))) {
        play_se(SE_CANCEL);
        return ANSWER_RIGHT;
    }
    if (keys & (KEY_LEFT | KEY_RIGHT)) {
        st->confirm_yes ^= 1u;
        play_se(SE_CURSOR);
    }
    return ANSWER_NONE;
}

static void update_unlock_warning(OptionsState *st) {
    u32 answer = update_warning(st);
    if (answer != ANSWER_NONE) st->screen = SCREEN_OPTIONS;
    if (answer == ANSWER_LEFT) {
        st->unlock_all = 1;
        st->changed = 1;
        play_se(SE_DECIDE);
    }
}

static void draw_warning(OptionsState *st, u32 draw) {
    draw_panel(-4, PANEL_Y, 264, PANEL_H);
    draw_plate(YES_X, CONFIRM_Y, CONFIRM_W);
    draw_plate(NO_X, CONFIRM_Y, CONFIRM_W);
    CURSOR_FRAME((st->confirm_yes ? YES_X : NO_X) + 1, CONFIRM_Y + 1, CONFIRM_W - 2, 30, 1);
    request_draw(st, draw);
}

static void draw_options_screen(OptionsState *st) {
    if (st->screen == SCREEN_CONFIRM) {
        draw_warning(st, DRAW_CONFIRM);
        return;
    }
    for (s32 row = 0; row < ROW_COUNT; row++) {
        draw_panel(PLATE_X, ROW_Y(row), PLATE_W, ROW_H);
    }
    CURSOR_FRAME(PLATE_X + 1, ROW_Y(st->row) + 1, PLATE_W - 2, ROW_H - 2, 1);
    request_draw(st, DRAW_SCREEN);
}

/* Blink, hold, and turn the pressed button with the timing of New Game. */
static void draw_opening(OptionsState *st, const MenuButton *opt, u8 *cursor) {
    u32 t = st->press++;
    if (t >= 35u) {
        st->screen = SCREEN_OPTIONS;
        CURSOR_FRAME(PLATE_X + 1, ROW_Y(ROW_ENHANCED) + 1, PLATE_W - 2, ROW_H - 2, 0);
        cursor[1] = 1; /* move the frame in from the screen edges */
        return;
    }
    if (t <= 20u) CURSOR_FRAME(opt->x + 1, opt->y + 1, 158, 30, 1);
    if (t == 21u) cursor[0] = 0; /* hide the frame and reset it */
    if ((t >= 1u && t <= 6u) || (t >= 11u && t <= 16u)) return;
    st->tilt = (u8)(t > 31u ? t - 31u : 0u);
    draw_button(opt->x, opt->y, 160, st->tilt * (24 * 0x10000 / 360), 1);
    st->button_y = (u8)opt->y;
    request_draw(st, DRAW_BUTTON);
}

#define GET_SLOT() (((u32 (*)(void))GET_SLOT_ADDR)()) /* slot of the current language */

/* Replaces the function that reads this flag of the save header. Without the flag, the
 * load screen has one button, and it starts the chapter from its beginning. */
u32 qol_saved_mid_chapter(void) {
    return !STATE->start_chapter && ((const volatile u8 *)MID_CHAPTER_ADDR)[GET_SLOT()];
}

/* Read the checksum and the script tag of the save slot. Returns 1 when finished. */
static u32 save_check_finished(OptionsState *st) {
    u32 offset = ((const u32 *)SLOT_OFFSETS_ADDR)[GET_SLOT()] + (st->save_word ? SCRIPT_TAG_OFF : 0u);
    u32 status = transfer(st, CARD_READ, &st->save_words[st->save_word], 4u, offset);
    if (status == CARD_PENDING) return 0;
    if (status == CARD_OK && !st->save_word) {
        st->save_word = 1;
        return 0;
    }
    /* Show the warning after a read error, because the scripts are not known. */
    st->screen = status == CARD_OK && qol_same_scripts(st->save_words[0], st->save_words[1]) ? SCREEN_TITLE : SCREEN_VERSION;
    st->confirm_yes = 0;
    return 1;
}

static void draw_options_button(OptionsState *st, const MenuButton *opt) {
    draw_plate(opt->x, opt->y, 160);
    st->button_y = (u8)opt->y;
    st->tilt = 0;
    request_draw(st, DRAW_BUTTON);
}

/* The title menu with the cursor on Continue, in a frame without the original handler. */
static void draw_idle_title(OptionsState *st, const MenuButton *buttons) {
    CURSOR_FRAME(buttons[BTN_CONTINUE].x + 1, buttons[BTN_CONTINUE].y + 1, 158, 30, 1);
    draw_options_button(st, &buttons[BTN_OPTIONS]);
}

/*
 * Continue for a save in the middle of a chapter: compare the scripts, and show a
 * warning when they are different. Returns 1 when the original handler can start the
 * game. KEYS_PRESSED then contains the button press that the handler expects.
 */
static u32 update_continue(OptionsState *st, MenuButton *buttons) {
    MenuButton *button = &buttons[BTN_CONTINUE];
    if (st->screen == SCREEN_CHECK) {
        if (!save_check_finished(st)) {
            draw_idle_title(st, buttons);
            return 0;
        }
        if (st->screen == SCREEN_VERSION) {
            buttons[0].hidden = 1;
            button->hidden = 1;
            play_se(SE_DECIDE);
        }
    } else {
        u32 answer = update_warning(st);
        if (answer != ANSWER_NONE) {
            st->screen = SCREEN_TITLE;
            buttons[0].hidden = 0;
            button->hidden = 0;
        }
        if (answer == ANSWER_RIGHT) {
            draw_idle_title(st, buttons);
            return 0;
        }
        if (answer == ANSWER_LEFT) st->start_chapter = 1;
    }
    if (st->screen == SCREEN_VERSION) {
        draw_warning(st, DRAW_VERSION);
        return 0;
    }
    KEYS_PRESSED = KEY_A;
    return 1;
}

/* Replaces the title menu's input state (title_menu_table[2]). */
void qol_title_input(u8 *work) {
    OptionsState *st = STATE;
    u8 *menu = work + work[MENU_INDEX_OFF] * 188u;
    MenuButton *buttons = (MenuButton *)(menu + 28);
    MenuButton *opt = &buttons[BTN_OPTIONS];
    u32 last = HAS_SAVE() ? BTN_CONTINUE : 0u; /* last built-in button */

    if (st->io != IO_IDLE && st->screen == SCREEN_TITLE && !load_settings(st)) {
        return;
    }
    if (st->screen == SCREEN_OPTIONS) {
        update_options_screen(st);
    } else if (st->screen == SCREEN_CONFIRM) {
        update_unlock_warning(st);
    } else if (st->screen == SCREEN_SAVING && (!st->changed || save_settings(st))) {
        st->screen = SCREEN_TITLE;
        buttons[0].hidden = 0;
        buttons[BTN_CONTINUE].hidden = last != BTN_CONTINUE;
    }
    if (st->screen == SCREEN_OPENING) {
        draw_opening(st, opt, &work[MENU_INDEX_OFF - 8]);
        if (st->screen == SCREEN_OPENING) return;
    }
    if (st->screen == SCREEN_CHECK || st->screen == SCREEN_VERSION) {
        if (update_continue(st, buttons)) ((void (*)(u8 *))ORIG_TITLE_INPUT)(work);
        return;
    }
    if (st->screen != SCREEN_TITLE) {
        draw_options_screen(st);
        return;
    }

    opt->x = buttons[0].x;
    opt->y = (s16)(buttons[last].y + 40);

    if (work[MENU_INDEX_OFF - 8] == MENU_READY) {
        u32 keys = KEYS_PRESSED;
        u32 cursor = MENU_CURSOR;
        if ((keys & KEY_SELECT) || ((keys & KEY_A) && cursor == BTN_OPTIONS) ||
            touch_in_rect(opt->x + 8, opt->y, 144, 32)) {
            MENU_CURSOR = BTN_OPTIONS;
            st->screen = SCREEN_OPENING;
            st->press = 0;
            st->row = ROW_ENHANCED;
            buttons[0].hidden = 1;
            buttons[BTN_CONTINUE].hidden = 1;
            play_se(SE_TITLE);
            draw_opening(st, opt, &work[MENU_INDEX_OFF - 8]);
            return;
        }
        if (keys & (KEY_UP | KEY_DOWN)) {
            /* The original code only toggles between buttons 0 and 1. */
            if (keys & KEY_DOWN) {
                cursor = cursor == BTN_OPTIONS ? 0u : cursor == last ? BTN_OPTIONS : cursor + 1u;
            } else {
                cursor = cursor == 0u ? BTN_OPTIONS : cursor == BTN_OPTIONS ? last : cursor - 1u;
            }
            MENU_CURSOR = (u8)cursor;
            KEYS_PRESSED = (u16)(keys & ~(KEY_UP | KEY_DOWN));
            play_se(SE_CURSOR);
        }
    }

    if (last == BTN_CONTINUE && (((KEYS_PRESSED & KEY_A) && MENU_CURSOR == BTN_CONTINUE) ||
                                 (!(KEYS_PRESSED & KEY_A) && touch_in_rect(opt->x + 8, buttons[last].y, 144, 32)))) {
        st->start_chapter = 0;
        if (qol_saved_mid_chapter()) {
            MENU_CURSOR = BTN_CONTINUE;
            st->screen = SCREEN_CHECK;
            st->save_word = 0;
            update_continue(st, buttons);
            return;
        }
    }

    ((void (*)(u8 *))ORIG_TITLE_INPUT)(work); /* also moves the cursor frame */
    if (menu[2] == 2u) draw_options_button(st, opt); /* still accepting input */
}
