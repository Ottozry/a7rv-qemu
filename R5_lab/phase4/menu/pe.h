/* SPDX-License-Identifier: GPL-2.0-or-later
 * Limited MMIO command processor. Only the single-register packets observed
 * in this guest are accepted. A partial/unknown packet blocks completion. */
#ifndef R5_PE_H
#define R5_PE_H
#include <stdint.h>
#define R5_PE_BIT UINT32_C(0x01000000)
#define R5_SP_BIT UINT32_C(0x10000000)
#define R5_PAD UINT32_C(0xdecaface)
typedef struct {
    uint32_t pe[4096];
    uint32_t phase, reg, data, committed, syncs;
    uint32_t pending, status, enable, fault;
    unsigned compact;
#ifdef R5_SP
    uint32_t sp[4096], sphase, sreg, sword, swrites, ssyncs;
#endif
} R5Engine;
static inline unsigned r5_level(const R5Engine *e) {
    return (e->enable & e->status)!=0;
}
static inline void r5_commit(R5Engine *e) {
    e->pe[e->reg]=e->data;
    ++e->committed;
    if (e->reg==0 && e->data==1) {
        ++e->syncs;
        e->pending|=R5_PE_BIT;
    }
    e->phase=0;
}
static inline void r5_cword(R5Engine *e,uint32_t v) {
    if (e->fault) return;
    switch (e->phase) {
    case 0:
        if ((v&0xff000fffU)!=0x48000001U) {e->fault=1; return;}
        e->reg=(v>>12)&4095;
        e->phase=1;
        break;
    case 1:
        e->data=v;
        e->phase=2;
        if (e->compact) r5_commit(e);
        break;
    case 2:
        if (v!=R5_PAD) {e->fault=2; return;}
        r5_commit(e);
        break;
    }
}
#ifdef R5_SP
/* Accept only the one-register, padded SP stream observed in 'media'.
 * No synthetic completions for unknown commands or incomplete writes. */
static inline void r5_sword(R5Engine *e,uint32_t v) {
    if (e->fault) return;
    switch (e->sphase) {
    case 0:
        if (v==0xd000 && e->swrites) e->sphase=3;
        else if ((v&0xf000ffffU)==0xb000) {
            e->sreg=v>>16;
            e->sphase=1;
        } else e->fault=4;
        break;
    case 1:
        e->sword=v;
        e->sphase=2;
        break;
    case 2:
        if (v!=R5_PAD) { e->fault=5;return; }
        e->sp[e->sreg]=e->sword;
        e->swrites++;
        e->sphase=0;
        break;
    case 3:
        if (v!=R5_PAD) { e->fault=6;return; }
        e->ssyncs++;
        e->pending|=R5_SP_BIT;
        e->sphase=0;
        break;
    }
}
#endif
static inline void r5_engine_drain(R5Engine *e) {
    if (!e->fault) e->status|=e->pending;
    e->pending=0;
}
#endif
