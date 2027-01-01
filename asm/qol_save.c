/* After a save with START, the prompt also asks about the title screen. Saves contain a tag that identifies the scripts. */
#include "qol_common.h"

#define PROMPT_STATE  G_MAIN_U8(0x09u)
#define PROMPT_STEP   G_MAIN_U8(0x0Au)
#define PROMPT_FORCED G_MAIN_U8(0x0Bu) /* the prompt at the end of a chapter */
#define ANSWER        G_MAIN_U8(0x23u) /* 0 Yes, 1 No */
enum { STATE_ASK = 3, STATE_DONE = 7 };
#define DONE_FRAMES   60u /* "Game saved." is shown this long */

/* 1 while the prompt asks about the title screen. The last byte of the hotspot area is free. */
#define ASK_TITLE (*(volatile u8 *)(QOL_HOTSPOT_STATE + 0x7FFu))

/* "Return to title screen?" with the commands of the message "Save your game?". It is
 * here because a change to the scripts makes saves from older versions invalid. */
static const u16 TITLE_QUESTION[] = {
    0x00, 0x0B, 1, 0x42, 0, 0x5D, 1, 0x48, 9, 54, 0x01,
    155, 168, 183, 184, 181, 177, 383, 183, 178, 383, 183, 172, 183, 175,
    168, 383, 182, 166, 181, 168, 168, 177, 191,
    0x03, 0, 0x5D, 0, 0x0B, 255, 0x42, 1, 0x45, 0x0D,
};
#define QUESTION_END (TITLE_QUESTION + sizeof(TITLE_QUESTION) / 2u - 10u) /* the commands after the text */

/* The game's copy of BLDCNT and BLDALPHA. Its offset from the DISPCNT copy is the same in all games. */
#define SHADOW_BLEND (*(volatile u32 *)(SHADOW_DISPCNT_MAIN_ADDR - 8u))
/* Position in the script of the prompt */
#define PROMPT_SCRIPT (*(const u16 *volatile *)(((u8 *(*)(void))PROMPT_MESSAGE_ADDR)() + 0x0Cu))

/* Replaces the state that shows "Game saved." and then goes to the title screen. Ask
 * first: the state that follows a failed save shows the prompt again when A is pressed. */
void qol_save_done(u8 *work) {
    if (!qol_extras_on() || PROMPT_FORCED || ASK_TITLE) {
        ((void (*)(u8 *))ORIG_SAVE_DONE_ADDR)(work);
        return;
    }
    if (++PROMPT_STEP < DONE_FRAMES) return;
    PROMPT_STEP = DONE_FRAMES;
    u16 keys = KEYS_PRESSED;
    KEYS_PRESSED = KEY_A;
    ((void (*)(u8 *))SAVE_RETRY_ADDR)(work);
    KEYS_PRESSED = keys;
    if (PROMPT_STATE != STATE_ASK) return; /* the message is not complete */
    ASK_TITLE = 1;
    ANSWER = 1;
    PROMPT_SCRIPT = TITLE_QUESTION;
}

/* Replaces the state that asks and saves. Yes to the second question does not save again. */
void qol_save_ask(u8 *work) {
    if (ASK_TITLE) {
        /* In two of the games, the menu starts the message "Do not turn off the power." for Yes. */
        const u16 *script = PROMPT_SCRIPT;
        if (script < TITLE_QUESTION || script > QUESTION_END + 10u) {
            u32 blend = SHADOW_BLEND;
            ((void (*)(u32))START_MESSAGE_ADDR)(1u); /* erases its first letter */
            SHADOW_BLEND = blend;
            PROMPT_SCRIPT = QUESTION_END;
        }
        if (PROMPT_STEP && !ANSWER) {
            PROMPT_STATE = STATE_DONE;
            PROMPT_STEP = DONE_FRAMES - 16u; /* the fade starts before the button "Saving..." */
            return;
        }
    }
    ((void (*)(u8 *))ORIG_SAVE_ASK_ADDR)(work);
}

/* Replaces the state that leaves the prompt: title screen for Yes, scene for No. */
void qol_save_exit(u8 *work) {
    ASK_TITLE = 0;
    ((void (*)(u8 *))ORIG_SAVE_EXIT_ADDR)(work);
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
