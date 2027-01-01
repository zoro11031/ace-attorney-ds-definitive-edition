/* Saving with START returns to the scene. Saves contain a tag that identifies the scripts. */
#include "qol_common.h"

#define ANSWER_OFF 0x23u /* 0 Yes, 1 No */

#define MENU_REQUEST_OFF   (MENU_INDEX_OFF - 1u)
#define REQUEST_CLOSE      35u /* sent to the menu when a scene is restored */
#define PHASE_NO           3u
#define STEP_WAIT_REQUEST  3u

/* Replaces the state of the save prompt that leaves it. The game goes to the
 * title screen here for Yes and restores the scene for No. A failed save goes
 * back to the prompt, so Yes means that the save is complete. Saves at the end
 * of a chapter leave through a different state. */
void qol_save_exit(u8 *work) {
    if (qol_extras_on()) work[ANSWER_OFF] = 1;
    ((void (*)(u8 *))ORIG_SAVE_EXIT_ADDR)(work);
}

/* Replaces the menu phase that follows Yes. Only the phase that follows No can
 * close the save panel and show the previous menu, so it handles that request. */
void qol_save_yes_menu(u8 *work) {
    if (work[MENU_REQUEST_OFF] != REQUEST_CLOSE) {
        ((void (*)(u8 *))ORIG_SAVE_YES_MENU_ADDR)(work);
        return;
    }
    u8 *menu = work + work[MENU_INDEX_OFF] * 188u;
    menu[1] = PHASE_NO;
    menu[2] = STEP_WAIT_REQUEST;
    ((void (*)(u8 *))SAVE_NO_MENU_ADDR)(work);
}

/*
 * A save in the middle of a chapter contains positions in the scripts, so it works only
 * with the scripts that it was made with. SCRIPT_TAG_OFF is a word of the save slot that
 * the games write to the card and do not use. It contains a mix of the script ID and the
 * checksum of the slot without the tag. A game without this code can write an old tag
 * again, but then the checksum is different.
 */
const volatile u32 qol_script_id[2] = {0x44495351u, 0}; /* "QSID", ID from set_script_id() in tools/arm9_patch.py */

static u32 script_tag(u32 checksum) {
    u32 x = (checksum ^ qol_script_id[1]) * 0x9E3779B1u;
    return (x ^ x >> 15) * 0x85EBCA6Bu;
}

/* Replaces the function that writes the checksum, the sum of the slot's words. */
void qol_save_checksum(void) {
    volatile u32 *checksum = (volatile u32 *)SLOT_BUFFER_ADDR;
    volatile u32 *tag = (volatile u32 *)(SLOT_BUFFER_ADDR + SCRIPT_TAG_OFF);
    *tag = 0;
    ((void (*)(void))SLOT_CHECKSUM_ADDR)();
    *tag = script_tag(*checksum);
    *checksum += *tag;
}

/* Arguments: the first word of a slot and its tag. */
u32 qol_same_scripts(u32 checksum, u32 tag) {
    return tag == script_tag(checksum - tag);
}
