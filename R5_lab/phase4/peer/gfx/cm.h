/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef R5_CM_H
#define R5_CM_H
#include <stdint.h>
#include "pe.h"
#ifdef R5_SPRITES
#include "sprite.h"
#endif
#define R5_BUS_BASE UINT64_C(0x400000000)
#define R5_LO UINT32_C(0x31600000)
#define R5_HI UINT64_C(0x100000000)
#define R5_CMF_WORDS 16384
typedef struct {
    uint32_t head,base,completed,draws,blocked;
    uint32_t surface,seq,width,height,stride;
#ifdef R5_SPRITES
    R5Clip clip;
    unsigned dirty;
#ifdef R5_SCREEN
    uint32_t screen[2],retry;
#endif
    char last[65];
#endif
} R5Cmf;
typedef int (*R5Raster)(void *,R5Engine *);
static inline int r5_range(uint64_t off,uint64_t bytes) {
#ifdef R5_SPRITES
    return off>=R5_LO && r5_region(off,bytes,1);
#else
    return bytes && off>=R5_LO && off<R5_HI && bytes<=R5_HI-off;
#endif
}
/* CMF::Set @0xa2d8: stored word count - 1, queue selection in bit 30.
   The 32-bit command pointer is in units of words. */
static inline unsigned r5_cmf_size(uint32_t tag,uint32_t ptr){
    uint32_t n=(tag&0xffff)+1;
    if ((tag>>16)!=0x4000 || n>R5_CMF_WORDS||!r5_range(4ull*ptr,n*4))return 0;
    return n;
}
/* The compact direct FIFO and the padded macro stream are distinct. A
   malformed PE macro, or any unknown sprite, cannot complete an IRQ. */
static inline int r5_cmf_pe(R5Engine *e,const uint32_t *p,unsigned n,R5Raster render,
                     void *opaque,unsigned *bad){
    unsigned at=0;
    if(e->phase||e->sphase||e->fault)return 1;
    while(at<n){
        *bad=at;
        uint32_t hdr=p[at];
        if(n-at<3 || (hdr&0xf000ffffu)!=0xe000u || p[at+2]!=R5_PAD)return 2;
        unsigned reg=hdr>>16;
        uint32_t data=p[at+1];
        if(!reg && data>1)return 3;
        if(reg==0xb00 && (data!=1 || render(opaque,e)))return 4;
        e->pe[reg]=data;
        if(!reg && data==1){e->pending|=R5_PE_BIT;e->syncs++;}
        e->committed++;
        at+=3;
    }
    return 0;
}
#endif
