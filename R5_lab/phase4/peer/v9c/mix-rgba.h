/* SPDX-License-Identifier: GPL-2.0-only
 * Provisional VFXMIX 4.00 OSD setting (A/B RGBA4444, B above A).
 * Treat 0 alpha as transparent. Blend weights and z-order are
 * hardware hypotheses, not a claim of colour accuracy. */
#ifndef R5_MIX_RGBA_C
#define R5_MIX_RGBA_C
#include <stdint.h>
#include <stdbool.h>
typedef struct {uint64_t addr;unsigned bytes,pitch,rows;} MixPlaneC;
static inline bool mix_plane_c(const uint32_t *d,bool dst,MixPlaneC *p)
{
    uint64_t addr=((uint64_t)d[6]<<24)+d[8];
    if(!(d[0]&1) || (d[0]&~3u) || d[3] || d[5] || !d[9] || d[9]>4096 ||
       d[10]>8192 || d[11]>=2048 || ((addr|d[9]|d[10])&1))return false;
    uint64_t end=addr+((uint64_t)d[9]+d[10])*d[11]+d[9];
    if(dst){
        if(addr<0x3fe800000ull || end>0x3fed00000ull)return false;
        addr-=0x300000000ull;
    }else if(addr<0x3d2a1000u || end>0x3d625000ull)return false;
    *p=(MixPlaneC){addr,d[9],d[9]+d[10],d[11]+1};
    return true;
}
static inline uint16_t mix_over_c(uint16_t back,uint16_t front)
{
    unsigned a=front&15,b=back&15;
    if(!a)return back;
    if(a==15 || !b)return front;
    unsigned norm=a*15+b*(15-a);
    unsigned result=(norm+7)/15;
    for(unsigned j=4;j<=12;j+=4){
        unsigned v=((back>>j)&15)*b*(15-a)+((front>>j)&15)*a*15;
        result|=((v+norm/2)/norm)<<j;
    }
    return (uint16_t)result;
}
static inline uint32_t mix_stamp_c(uint32_t h,const uint8_t *p,unsigned bytes)
{
    for(unsigned i=0;i<bytes;i++)h=(h^p[i])*16777619u;
    return h;
}
#endif
