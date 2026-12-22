/* SPDX-License-Identifier: GPL-2.0-or-later
 * 7RM5 4.00 AP vmlinux.bin+0x31f060..0x31f168. A four-controller
 * mode register interface, independent of the QEMU RAM data path.
 * One microsecond is a simulation delay, not a measured DRAM latency.
 */
#ifndef R5_DDRC_H
#define R5_DDRC_H
#include <stdbool.h>
#include <stdint.h>
#define R5_DDRC_BASE UINT64_C(0xf105a000)
#define R5_DDRC_DONE (1u<<26)
#define R5_DDRC_NS INT64_C(1000)
typedef struct {
    uint32_t stage[2], command;
    unsigned submitted, completed, selected, written;
    uint8_t mode[2];
    int64_t when;
    bool ready, busy, done;
} R5Ddr;

static inline void r5_ddr_advance(R5Ddr *c,int64_t now)
{
    if(!c->busy || now<c->when || now-c->when<R5_DDRC_NS)return;
    c->mode[c->selected]=c->stage[c->selected]>>(16*c->selected);
    c->busy=false;
    c->done=true;
    ++c->completed;
}

static inline bool r5_ddr_put(R5Ddr *c,unsigned reg,uint32_t value,int64_t now)
{
    r5_ddr_advance(c,now);
    if(c->busy)return false;
    switch(reg){
    case 0x454:
        if(value!=R5_DDRC_DONE)return false;
        c->done=false;
        c->ready=true;
        c->written=0;
        return true;
    case 0x314:case 0x334:{
        unsigned lane=reg==0x334;
        c->stage[lane]=value;
        c->written|=1u<<lane;
        return true;
    }
    case 0x2c4:{
        unsigned lane=(value>>8)&1;
        if((value&~0x100u)!=0x02800011 || !c->ready || !(c->written&(1u<<lane)))return false;
        c->selected=lane;
        c->command=value;
        c->ready=false;
        c->when=now;
        c->busy=true;
        ++c->submitted;
        return true;
    }
    default:return false;
    }
}

static inline bool r5_ddr_get(R5Ddr *c,unsigned reg,uint32_t *v,int64_t now)
{
    r5_ddr_advance(c,now);
    switch(reg){
    case 0x44c:*v=c->done?R5_DDRC_DONE:0;return true;
    case 0x314:case 0x334:*v=c->stage[reg==0x334];return true;
    case 0x2c4:*v=c->command;return true;
    default:return false;
    }
}
#endif
