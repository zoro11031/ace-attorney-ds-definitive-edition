/*
 * Shared definitions for the ARM9 QoL code. Every C file is compiled once per
 * game as freestanding ARM code for ITCM. Addresses arrive as -D defines from
 * tools/arm9_patch.py.
 *
 * Main RAM layout at QOL_STATE_ADDR (zeroed on boot, never used by the heap):
 *   +0x0000  Options state      0x2800 bytes     (qol_options.c)
 *   +0x2800  Hotspot indicators 0x0800 bytes     (qol_hotspot.c)
 *   +0x3000  Dialogue backlog   0xB000 bytes     (qol_backlog.c)
 */
#ifndef QOL_COMMON_H
#define QOL_COMMON_H

typedef unsigned char  u8;
typedef unsigned short u16;
typedef unsigned int   u32;
typedef signed short   s16;
typedef signed int     s32;

#define QOL_HOTSPOT_STATE (QOL_STATE_ADDR + 0x2800u)
#define QOL_BACKLOG_STATE (QOL_STATE_ADDR + 0x3000u)
/* 16 KB image of the main OBJ VRAM for the title menu. It is inside Backlog.vram,
 * which is not in use on the title screen. */
#define OBJ_IMAGE         ((u32 *)(QOL_BACKLOG_STATE + 0x2000u))
#define OBJ_IMAGE_SIZE    0x4000u
/* The game's OBJ VRAM and palettes 12 to 15 while the title menu shows other OBJs. They
 * follow OBJ_IMAGE and use Backlog.box, which is empty on the title screen. */
#define OBJ_BACKUP        ((u32 *)(QOL_BACKLOG_STATE + 0x6000u))
#define PALETTE_BACKUP    ((u16 *)(QOL_BACKLOG_STATE + 0xA000u))
#define LABEL_BUFFER      ((u32 *)(QOL_STATE_ADDR + 0x2600u)) /* 512 bytes, the last unpacked label cell */

/* POWCNT1 bit 15 is clear in all three games: the Main engine drives the bottom
 * touch screen. BG0 is the 3D layer, which the games use to draw UI sprites. */
#define REG_DISPCNT      (*(volatile u32 *)0x04000000u)
#define REG_BG0CNT       (*(volatile u16 *)0x04000008u)
#define REG_BG0HOFS      (*(volatile u16 *)0x04000010u)
#define REG_BG0VOFS      (*(volatile u16 *)0x04000012u)
#define BG_PALETTE_MAIN  ((volatile u16 *)0x05000000u)
#define OBJ_PALETTE_MAIN ((volatile u16 *)0x05000200u)
#define BG_VRAM_MAIN     ((volatile u16 *)0x06000000u)
#define OBJ_VRAM_MAIN    ((volatile u16 *)0x06400000u) /* 16 KB, VRAM bank F */

/* Copied to OAM every VBlank, right after qol_vblank() returns. */
#define SHADOW_OAM_MAIN  ((volatile u16 *)SHADOW_OAM_MAIN_ADDR)

/* g_key: +0 held, +2 pressed this frame, +8 repeated while held */
#define KEYS_HELD        (*(volatile u16 *)(G_KEY_ADDR + 0u))
#define KEYS_PRESSED     (*(volatile u16 *)(G_KEY_ADDR + 2u))
#define KEYS_REPEAT      (*(volatile u16 *)(G_KEY_ADDR + 8u))
#define KEY_A      0x0001u
#define KEY_B      0x0002u
#define KEY_SELECT 0x0004u
#define KEY_START  0x0008u
#define KEY_RIGHT  0x0010u
#define KEY_LEFT   0x0020u
#define KEY_UP     0x0040u
#define KEY_DOWN   0x0080u
#define KEY_R      0x0100u
#define KEY_L      0x0200u
#define LID_CLOSED       (*(volatile u16 *)0x027FFFA8u & 0x8000u)

#define G_MAIN_U8(off)   (*(volatile u8 *)(G_MAIN_ADDR + (off)))

/* Sound effect IDs, identical in all three games */
#define SE_CURSOR  42u
#define SE_DECIDE  43u
#define SE_CANCEL  44u
#define SE_TITLE   58u /* New Game and Continue */

#define RGB15(r, g, b) ((u16)((r) | ((g) << 5) | ((b) << 10)))

static inline void copy_u16(volatile u16 *dst, const volatile u16 *src, u32 count) {
    for (u32 i = 0; i < count; i++) {
        dst[i] = src[i];
    }
}

/* Fast 32-bit transfers for VRAM, in qol_hooks.S. The addresses must be word aligned. */
void copy_words(volatile void *dst, const volatile void *src, u32 count); /* count % 8 == 0 */
void swap_words(volatile void *a, volatile void *b, u32 count);           /* count % 4 == 0 */

static inline void play_se(u32 id) {
    ((void (*)(u32))PLAY_SE_ADDR)(id);
}

/* True on the frame a tap starts inside the rectangle. */
static inline int touch_in_rect(int x, int y, int w, int h) {
    const volatile u8 *touch = (const volatile u8 *)G_TOUCH_ADDR;
    if (touch[0] != 4) {
        return 0;
    }
    int tx = *(const volatile u16 *)(touch + 2);
    int ty = *(const volatile u16 *)(touch + 4);
    return tx >= x && tx < x + w && ty >= y && ty < y + h;
}

/* 0 when Quality of Life is off. The backlog, the Examine icons, and saving
 * without quitting check this. The other options do not depend on it. */
u32 qol_extras_on(void);

/* 1 when a save slot has the tag of these scripts, in qol_save.c. Arguments: the
 * first word of the slot and the word at SCRIPT_TAG_OFF. */
u32 qol_same_scripts(u32 checksum, u32 tag);

/* Optional per-frame feature hooks, called from qol_vblank() when defined. */
void hotspot_vblank(void) __attribute__((weak));
void backlog_vblank(void) __attribute__((weak));

#endif
