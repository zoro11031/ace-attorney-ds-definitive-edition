/* Saving with START returns to the scene instead of the title screen. */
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
