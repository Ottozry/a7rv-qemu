/* SPDX-License-Identifier: GPL-2.0-or-later
 * Integer RGBA conversions for the little-endian R5 command engine.
 * Factor assignments inferred by AlphaPrism E9445, not panel-calibrated.
 * Blend state uses packed R:G:B:A, with alpha in the low byte. */
#ifndef R5_PIXELS_H
#define R5_PIXELS_H
#include <stdint.h>
typedef struct {
    unsigned mode,fac,c8,c9,global;
} R5Mix;

static inline unsigned r5_byte_depth(uint32_t code){
    switch(code&255){
    case 0x14:return 2;
    case 0x21:return 1;
    case 0:return 4;
    default:return 0;
    }
}
static inline uint32_t r5_unpack16(uint16_t p){
    return ((uint32_t)(p>>12)<<24|(uint32_t)(p&3840)<<8|(p&240)<<4|(p&15))*17U;
}
static inline uint16_t r5_pack16(uint32_t v){
    return ((v>>16)&0xf000)|((v>>12)&0xf00)|((v>>8)&240)|((v>>4)&15);
}
static inline uint32_t r5_unpack(const uint8_t *p,unsigned size){
    uint32_t w=p[0]|(uint32_t)p[1]<<8;
    return size==2?r5_unpack16(w):w|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);
}
static inline void r5_put(uint8_t *p,unsigned size,uint32_t v){
    if(size==2)v=r5_pack16(v);
    else{p[2]=v>>16;p[3]=v>>24;}
    p[0]=v;p[1]=v>>8;
}
static inline uint32_t r5_mask_rgba(uint32_t mask){
    uint32_t m=0;
    for(unsigned i=0;i<4;i++)if((mask>>i)&1)m|=255U<<(i*8);
    return m;
}
static inline int r5_mix_supported(R5Mix b){
    if(!b.mode)return 1;
    /* libgpe BitBlitDarkerCME +0xcf3c uses RGB=k:k:k from B04.
     * This exact factor keeps alpha and scales each source channel.
     * Do not accept 0x0c for unobserved factor combinations. */
    if(b.mode==1&&b.fac==0x000c0001U&&(b.c8&255)==255)return 1;
    if(b.mode!=1&&b.mode!=3)return 0;
    for(unsigned i=0;i<32;i+=8){
        switch((b.fac>>i)&255){
        case 0:case 1:case 4:case 5:case 8:case 9:break;
        default:return 0;
        }
    }
    return 1;
}
static inline uint32_t r5_mix(R5Mix b,uint32_t src,uint32_t dst){
    if(!b.mode)return src;
    unsigned a=src&255;
    if(b.mode==3)a=(a*b.global+127)/255;
    uint32_t v=0;
    if(b.mode==1&&b.fac==0x000c0001U){
        uint32_t tint=a;
        for(unsigned i=8;i<32;i+=8)
            tint|=((((src>>i)&255)*((b.c8>>i)&255)+127)/255)<<i;
        return tint;
    }
    unsigned k[]={0,255,0,0,a,255-a,0,0,b.c8&255,255-(b.c9&255)};
    for(int i=0;i<32;i+=8){
        unsigned sc=i?(src>>i)&255:a,dc=(dst>>i)&255;
        unsigned pair=b.fac>>(i?16:0);
        unsigned si=pair&255,di=(pair>>8)&255;
        if(si>=10||di>=10)return dst;
        unsigned c=(sc*k[si]+dc*k[di]+127)/255;
        v|=(c>255?255:c)<<i;
    }
    return v;
}
#endif
