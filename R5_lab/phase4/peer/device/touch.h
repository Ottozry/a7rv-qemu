/* One LCD contact, through the stock application queue on the virtual board.
 * See a7c2-qemu a372e5a report/2026-11-11-touchscreen. Verified separately
 * against ILCE-7RM5 4.00 appFw.so: 0x1801754 queue, 0x1801d70..0x1801ec4
 * phase and signed coordinates, 0x17ff88c move sampling, 0x17ff974 release.
 * Caller serializes events and defines r5_send_app_input(words[8]) first.
 */
#ifndef R5_DEVICE_TOUCH_H
#define R5_DEVICE_TOUCH_H
enum { R5_TP_UP = 0, R5_TP_DOWN = 1, R5_TP_MOVE = 2 };

static struct {
    int active;
    int x, y;
} r5_tp;

static int r5_touch(int phase, int x, int y)
{
    if ((unsigned)phase > R5_TP_MOVE || (unsigned)x >= 640 || (unsigned)y >= 480)
        return -22;
    if (phase == R5_TP_DOWN && r5_tp.active) return -16;
    if (!r5_tp.active && phase != R5_TP_DOWN)
        return phase == R5_TP_UP ? 0 : -22;

    /* AppFw caches the last DOWN/MOVE position and ignores UP coordinates.
     * Slot 0 only. The app decides if the event hits a touchable widget. */
    if (phase == R5_TP_UP) {
        x = r5_tp.x;
        y = r5_tp.y;
    }
    const unsigned words[8] = {0x270u, ((unsigned)x << 16) | (unsigned)y,
                               (unsigned)phase, 0, 0, 0, 0, 0};
    int rc = r5_send_app_input(words);
    if (rc) return rc;  /* retain ownership after a failed UP for a retry */
    r5_tp.active = phase != R5_TP_UP;
    r5_tp.x = x;
    r5_tp.y = y;
    return 0;
}

static inline int r5_touch_cancel(void)
{
    return r5_touch(R5_TP_UP, r5_tp.x, r5_tp.y);
}
#endif
