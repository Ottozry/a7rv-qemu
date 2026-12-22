/* SPDX-License-Identifier: GPL-2.0-only
 * A7R V 4.00 contacts, delivered through the same AppFw input queue as
 * the four encoders (include rotary.h first). Use on a single serial
 * command loop, for the lifetime of one running guest.
 *
 * The stock appFw.so key map at 0x371b978 and UIBIZ names at 0x4ef01f0
 * identify LOCK/RELEASE_LOCK (0x1d/1e) and CAP/RELEASE_CAP (0x0f/10).
 * The OFF switch follows the firmware's separate UPM input service.
 */
#ifndef R5_CONTACTS_H
#define R5_CONTACTS_H
#include <stdio.h>
#include <unistd.h>
#include "upm_off.h"

static int r5_shutter_level;

static int r5_contact_edge(unsigned code, int pressed)
{
    const unsigned event[8] = {code, 0, (unsigned)pressed, 0, 0, 0, 0, 0};
    int rc = r5_send_app_input(event);
    printf("R5_CONTACT code=%x state=%d rc=%d\n", code, pressed, rc);
    return rc;
}

/* Desired physical depth. Advance only on a successful queue submission.
 * Repeating a level is harmless. A failed send leaves a known state for
 * the next release or retry. A slow gesture holds indefinitely until the
 * next command, including across dial changes. */
static int r5_shutter(int level)
{
    if (level < 0 || level > 2)
        return -1;
    while (level != r5_shutter_level) {
        int down = level > r5_shutter_level;
        int stage = r5_shutter_level + down;
        int rc = r5_contact_edge(stage == 1 ? 0x1f1 : 0xa7, down);
        if (rc)
            return rc;
        r5_shutter_level += down ? 1 : -1;
        if (level != r5_shutter_level && down)
            usleep(50000);
    }
    return 0;
}

/* This requests power down only. The caller must check guest shutdown
 * and complete storage writeback before terminating the VM. */
static int r5_off(void)
{
    int rc = r5_shutter(0);
    if (rc)
        return rc;
    return r5_upm_off();
}
#endif
