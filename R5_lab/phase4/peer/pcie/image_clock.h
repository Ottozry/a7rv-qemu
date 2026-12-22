/* SPDX-License-Identifier: GPL-2.0-or-later
 * 7RM5 4.00, av-cam.bin+0x2a0bd8..0x2a0be8. Model only the PLL
 * request and lock handshake, with a deterministic simulated settling
 * delay. No claimed analog lock time. No CPU- or instruction-based action.
 */
#ifndef R5_IMAGE_CLOCK_H
#define R5_IMAGE_CLOCK_H
#include <stdint.h>
#include <stdbool.h>
#define R5_PLL_ADDRESS UINT64_C(0xf1388100)
#define R5_PLL_REQUEST (UINT32_C(1)<<27)
#define R5_PLL_LOCK    (UINT32_C(1)<<24)
#define R5_PLL_NS      INT64_C(50000)
typedef struct {
    uint32_t control;
    int64_t at;
    bool active;
    unsigned transitions, polls;
} R5ImageClock;

static inline void r5_clock_write(R5ImageClock *c,uint32_t v,int64_t now)
{
    uint32_t next=v&~R5_PLL_LOCK;
    if(c->control!=next) {
        c->control=next;
        c->active=false;
        c->at=now;
        c->polls=0;
        c->transitions++;
    }
}

static inline uint32_t r5_clock_read(R5ImageClock *c,int64_t now)
{
    if(!(c->control&R5_PLL_REQUEST))return c->control;
    if(!c->active) {
        ++c->polls;
        if(now>=c->at && now-c->at>=R5_PLL_NS)c->active=true;
    }
    return c->control|(c->active?R5_PLL_LOCK:0);
}
#endif
