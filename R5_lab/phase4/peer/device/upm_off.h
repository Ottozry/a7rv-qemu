/* SPDX-License-Identifier: GPL-2.0-only
 * Normal user power-down request for the isolated A7R V 4.00 guest.
 * Transport: libObj.so +0xce7b4 and appFw.so +0x35ae028.
 * Constants: AVBB_SCN_START_AUDIO.so DWARF, OFF_BY_KEY also in
 * appFw.so +0x5688918. Firmware retains its shutdown state machine.
 * A successful send proves queue submission only. Wait for the camera
 * application and a verified settings writeback before ending the VM.
 */
#ifndef R5_UPM_OFF_H
#define R5_UPM_OFF_H
#include <stdio.h>
#include <string.h>

static int r5_upm_off(void)
{
    const unsigned queue = 0x80920021, input = 0x807a0028;
    const unsigned request[4] = {
        0x00920141, /* UPM_CMD_OFF_FACTOR */
        7,          /* OFF_BY_KEY */
        0x1c,       /* OFF_TYPE_COLDOFF */
        0x21        /* OFF_NOREBOOT */
    };
    _Static_assert(sizeof request == 16, "UPM OFF packet");
    void *msg = NULL;
    int rc = r5_input_init();
    if (rc)
        return rc;
    rc = r5_app_ops.alloc(queue, &msg, sizeof request, 1);
    if (rc || !msg) {
        printf("R5_UPM_OFF alloc rc=%d\n", rc);
        return rc ? rc : -3;
    }
    r5_app_ops.source(msg, input);
    memcpy(msg, request, sizeof request);
    rc = r5_app_ops.send(queue, msg);
    if (rc)
        r5_app_ops.release(queue, msg);
    printf("R5_UPM_OFF factor=%u type=%x next=%x rc=%d\n",
           request[1], request[2], request[3], rc);
    return rc;
}
#endif
