/* Icon beside the Examine cursor: a magnifying glass over something that can be
 * examined, or a check mark if it has been examined. */
#include "qol_common.h"
#include "qol_icons.h"

typedef struct { u16 x, y; } Point;

/* Returns the message for the region at a screen position. Outside every region
 * it returns a "nothing here" message, which depends on the scene. */
#define HIT_TEST(point) (((u32 (*)(const Point *))HIT_TEST_ADDR)(point) & 0xFFFFu)
#define MESSAGE_READ(id) (((u32 (*)(u32, u32))MESSAGE_READ_ADDR)(G_MAIN_ADDR, id))
/* The game marks a message as read when the next message starts, so the last
 * message shown can be complete and not marked. */
#define LAST_MESSAGE (*(const volatile u16 *)(MESSAGE_WORK_ADDR + 0x4Au))
#define CURSOR ((const volatile Point *)EXAMINE_CURSOR_ADDR)
#define MESSAGE_BASE (G_MAIN_U8(0x2A) ? 256u : 0u)

#define PHASE_INPUT 2u

/* No sprite in the games uses these. */
#define OAM_ICON  0u
#define TILE_ICON 508u
#define PAL_ICON  15u

typedef struct {
    u8 frames; /* VBlanks left to show the icon */
    u8 icon;   /* ICON_* index */
    u8 shown;  /* icon index + 1 in VRAM and OAM, or 0 */
    u8 y;
    u16 x;
} HotspotState;

#define STATE ((HotspotState *)QOL_HOTSPOT_STATE)

/* Replaces the Examine entry in the game's table of menu handlers. */
void qol_examine_menu(u8 *work) {
    ((void (*)(u8 *))ORIG_EXAMINE_MENU)(work);
    const u8 *menu = work + work[MENU_INDEX_OFF] * 188u;
    if (menu[0] != 6 || menu[1] != PHASE_INPUT || !qol_extras_on()) return;

    static const Point outside = {0x4000, 0x4000};
    Point cursor = {CURSOR->x, CURSOR->y};
    u32 message = HIT_TEST(&cursor);
    if (message == HIT_TEST(&outside)) return;

    HotspotState *st = STATE;
    u32 read = message == LAST_MESSAGE || MESSAGE_READ(message + MESSAGE_BASE);
    st->icon = read ? ICON_CHECK : ICON_EXAMINE;
    st->x = cursor.x > 230 ? cursor.x - 25 : cursor.x + 9;
    st->y = (u8)(cursor.y < 42 ? cursor.y + 9 : cursor.y - 25);
    st->frames = 2; /* covers one late frame */
}

void hotspot_vblank(void) {
    HotspotState *st = STATE;
    volatile u16 *oam = SHADOW_OAM_MAIN + OAM_ICON * 4u;
    if (!st->frames) {
        if (st->shown) oam[0] = 0x0200u;
        st->shown = 0;
        return;
    }
    st->frames--;
    if (st->shown != st->icon + 1u) {
        copy_u16(OBJ_VRAM_MAIN + TILE_ICON * 16u, (const u16 *)ICONS[st->icon], 64u);
        copy_u16(OBJ_PALETTE_MAIN + PAL_ICON * 16u, ICON_PALETTE, 16u);
        st->shown = st->icon + 1u;
    }
    oam[0] = st->y;
    oam[1] = st->x | (1u << 14); /* 16x16 */
    oam[2] = TILE_ICON | (PAL_ICON << 12);
}
