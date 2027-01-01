/*
 * ARM entry stubs whose register contracts C cannot express.
 * Expects the defines DC_FLUSH_RANGE_ADDR and QOL_STATE_ADDR.
 * C code expects sp to be a multiple of 8. AGYE was built with 4-byte stack
 * alignment, so the stubs that call C align sp and keep the old value in r4.
 */
    .syntax unified
    .arm
    .section .text.entry, "ax"

    /*
     * Called via `bl` from MessageWork_Update.
     * Input:  r9 = msg->text_speed, r10 = msg
     * Output: r9 = effective frame delay
     * Clobbers: cpsr.
     */
    .global qol_text_speed_stub
    .type qol_text_speed_stub, %function
qol_text_speed_stub:
    push    {r0, r1, r2, r3, r4, r12, lr}
    mov     r4, sp
    bic     sp, sp, #7
    mov     r0, r9
    mov     r1, r10
    bl      qol_text_speed
    mov     r9, r0
    mov     sp, r4
    pop     {r0, r1, r2, r3, r4, r12, pc}

    /*
     * Replaces `asr r0, r0, #4` in the test of msg + 0x72. A result of 1 makes
     * the game ignore B in some scenes. Return 0 for it while Hold B to
     * Skip is All. QOL_STATE_ADDR + 5 is OptionsState.skip_off.
     */
    .global qol_no_skip_stub
    .type qol_no_skip_stub, %function
qol_no_skip_stub:
    push    {r1}
    ldr     r1, =QOL_STATE_ADDR + 5
    ldrb    r1, [r1]
    cmp     r1, #0
    asr     r0, r0, #4
    moveq   r0, #0
    pop     {r1}
    bx      lr

    /*
     * Replaces `bl DC_FlushRange(shadow_oam_main, 1024)` just before GX_LoadOam
     * in VBlank, then tail-calls DC_FlushRange with the original arguments.
     */
    .global qol_vblank_stub
    .type qol_vblank_stub, %function
qol_vblank_stub:
    push    {r0, r1, r2, r4, lr}
    mov     r4, sp
    bic     sp, sp, #7
    bl      qol_vblank
    mov     sp, r4
    pop     {r0, r1, r2, r4, lr}
    ldr     pc, =DC_FLUSH_RANGE_ADDR
    .ltorg

    /* copy_words(dst, src, count): the count is a multiple of 8. */
    .global copy_words
    .type copy_words, %function
copy_words:
    push    {r4, r5, r6, r7, r8, r9, r10, lr}
1:  ldm     r1!, {r3, r4, r5, r6, r7, r8, r9, r10}
    stm     r0!, {r3, r4, r5, r6, r7, r8, r9, r10}
    subs    r2, r2, #8
    bgt     1b
    pop     {r4, r5, r6, r7, r8, r9, r10, pc}

    /* swap_words(a, b, count): the count is a multiple of 4. */
    .global swap_words
    .type swap_words, %function
swap_words:
    push    {r4, r5, r6, r7, r8, r9, r10, lr}
1:  ldm     r0, {r3, r4, r5, r6}
    ldm     r1, {r7, r8, r9, r10}
    stm     r0!, {r7, r8, r9, r10}
    stm     r1!, {r3, r4, r5, r6}
    subs    r2, r2, #4
    bgt     1b
    pop     {r4, r5, r6, r7, r8, r9, r10, pc}
