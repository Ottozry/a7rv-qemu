/* SPDX-License-Identifier: GPL-2.0-only
 * 4.00 slot 24 is an internal field event. The panel output has its own
 * CDC and SYN programmed by the guest. Provisional double-rate phase:
 * scan the queued surface on the next SYN edge + CDC, without delaying
 * slot 24 itself or checking the upstream writer's progress. */
#ifndef R5_PANEL_TIME_H
#define R5_PANEL_TIME_H
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
typedef struct {
    uint32_t arm[2],desc[2][32],pending;
    uint64_t field;
} PanelLatchC;
static inline uint64_t panel_delay_ns_c(const uint32_t *r)
{
    uint32_t sel=r[0x1b8/4],phase=r[0x1bc/4],generator=r[0x9a0/4];
    uint64_t ticks=(generator&0x3ffffff)+1;
    if(!(r[0x1000/4]&1) || !(r[0x1404/4]&4) || (sel&15)!=1 ||
       !(generator>>31) || (phase&0x803fffff)>=ticks ||
       (r[0x9a4/4]&0x3ffffff)!=1 || 2*ticks!=r[0x1010/4]+1ull)return 0;
    return ((ticks+(phase&0x3fffff))*1000+53)/54;
}
static inline void panel_capture_c(PanelLatchC *l,unsigned slot,const uint32_t *d,uint32_t generation)
{
    if(!(d[0]&1))return;
    memcpy(l->desc[slot],d,sizeof(l->desc[slot]));
    l->arm[slot]=generation;
    l->pending|=1u<<slot;
}
static inline bool panel_same_c(const PanelLatchC *l,unsigned slot,const uint32_t *d,uint32_t generation)
{
    return (l->pending&(1u<<slot)) && generation==l->arm[slot] &&
           (d[0]&1) && !memcmp(l->desc[slot],d,sizeof(l->desc[slot]));
}
#endif
